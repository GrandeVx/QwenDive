#pragma once
#include "language.h"
#include <torch/script.h>
#include <png.h>

namespace qd {
struct Encoders {
    torch::jit::Module vision, speech;
    int height, width, layers, heads, dim, bins, max_audio;
    Tensor filters, window, past, history, mel;
    int length = 0;

    void load() {
        std::ifstream config("geometry"), f("mel.bin", std::ios::binary);
        config >> height >> width >> layers >> heads >> dim >> bins >> max_audio;
        TORCH_CHECK(config && height == 336 && width == 602 && layers == 24 && heads == 16 &&
                    dim == 64 && bins == 80 && max_audio == 1500);
        filters = read_tensor(f,{201,bins},at::kFloat).t().cpu();
        window = at::hann_window(400);
        vision = torch::jit::load("vision.pt");
        speech = torch::jit::load("speech.pt");
        past = at::empty({layers*2,1,heads,max_audio,dim},at::device(at::kCUDA).dtype(at::kBFloat16));
        reset();
    }

    void reset() {
        history = at::zeros({560}, at::kFloat);
        mel = Tensor();
        length = 0;
    }

    Tensor audio(const std::vector<int16_t>& pcm, int window_blocks=1) {
        TORCH_CHECK(pcm.size()==1600 && window_blocks>=1 && window_blocks<=10);
        auto samples = at::from_blob(const_cast<int16_t*>(pcm.data()),{1600},at::kShort).to(at::kFloat)/32768;
        history = at::cat({history,samples});
        // First chunk has 135 ms left padding + signal, aligned down to 130 ms.
        int n = history.size(0)-80;
        if (n >= 480000) {
            history = history.slice(0,160000).clone();
            n -= 160000;
            mel = Tensor();
        }
        // Keep the 400-sample STFT overlap and revisit the last reflected frame.
        int start = mel.defined() ? mel.size(1)-3 : 0;
        auto frames = history.slice(0,start*160,n).view({1,1,-1});
        auto padded = at::reflection_pad1d(frames,{200,200}).flatten();
        auto spectra = at::fft_rfft(padded.unfold(0,400,160).slice(0,0,-1)*window);
        auto features = at::mm(filters,spectra.abs().square().t()).clamp_min(1e-10).log10();
        mel = start ? at::cat({mel.slice(1,0,start+2),features.slice(1,2)},1) : features;
        // Only the pending suffix may change. Reuse earlier KV and overwrite the
        // old provisional positions with the window including this new block.
        int positions = 5*window_blocks;
        int offset = length - (positions-5);
        TORCH_CHECK(offset>=0, "Audio revision before session start");
        int count = 10*window_blocks + (n==1600*window_blocks+480 ? 2 : 4);
        auto x = mel.narrow(1,mel.size(1)-count-1,count);
        if (n>=80000) x = at::maximum(x,mel.amax()-8);
        x = ((x+4)/4).unsqueeze(0).to(past.options());
        if (offset+(count+1)/2 >= max_audio) offset = 0;
        auto pos = at::arange(offset,offset+positions,past.options().dtype(at::kLong));
        auto result = speech.forward({x,pos,past.narrow(3,0,offset)}).toTuple();
        TORCH_CHECK(result->elements()[0].toTensor().size(0)==window_blocks &&
                    result->elements()[1].toTensor().size(3)==positions, "Incompatible speech graph");
        past.narrow(3,offset,positions).copy_(result->elements()[1].toTensor());
        length = offset+positions;
        return result->elements()[0].toTensor();
    }

    Tensor image(const std::string& png, bool detail) {
        png_image p{};
        p.version = PNG_IMAGE_VERSION;
        struct Cleanup { png_image* p; ~Cleanup(){png_image_free(p);} } cleanup{&p};
        TORCH_CHECK(png_image_begin_read_from_memory(&p,png.data(),png.size()), "Invalid PNG");
        TORCH_CHECK(p.width && p.height && p.width<=1280 && p.height<=1280, "Invalid dimensions");
        p.format = PNG_FORMAT_RGB;
        auto rgb = at::empty({p.height,p.width,3},at::kByte);
        TORCH_CHECK(png_image_finish_read(&p,nullptr,rgb.data_ptr(),0,nullptr), "Incomplete PNG");
        auto chw = rgb.permute({2,0,1}).unsqueeze(0).to(at::kFloat);
        auto resize = [&](int scale) {
            return at::_upsample_bicubic2d_aa(chw,{scale*height,scale*width},false)
                .round().clamp(0,255).to(at::kByte).squeeze(0).permute({1,2,0}).contiguous().cuda();
        };
        std::vector<Tensor> parts{vision.forward({resize(1)}).toTensor()};
        if (detail && (p.width>unsigned(width) || p.height>unsigned(height))) {
            auto full = resize(2);
            for (int i=0; i<4; ++i) {
                auto tile = full.narrow(0,i/2*height,height).narrow(1,i%2*width,width).contiguous();
                parts.push_back(vision.forward({tile}).toTensor());
            }
        }
        return at::stack(parts);
    }
};
}
