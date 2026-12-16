#pragma once
#include <ATen/ATen.h>
#include <c10/cuda/CUDAStream.h>
#include <deque>
#include <fstream>
#include <set>

extern "C" int qd_mlp(const void*, const void*, const void*, const void*, const float*,
                      void*, void*, cudaStream_t);

namespace qd {
using at::Tensor;
using Ids = std::vector<int64_t>;
constexpr int capacity = 8512;

inline Tensor read_tensor(std::istream& f, at::IntArrayRef shape, at::ScalarType dtype = at::kBFloat16) {
    auto t = at::empty(shape, at::TensorOptions().dtype(dtype));
    if (!f.read(static_cast<char*>(t.data_ptr()), t.nbytes())) throw std::runtime_error("Short weights file");
    return t.cuda();
}

struct Matrix {
    Tensor rows, packed, scale;
    void load(std::istream& f, int out, int in) {
        rows = read_tensor(f, {out, in}, at::kFloat8_e4m3fn);
        packed = read_tensor(f, {out, in}, at::kFloat8_e4m3fn);
        scale = read_tensor(f, {}, at::kFloat);
    }
    Tensor apply(Tensor x) const {
        auto s = x.abs().amax().to(at::kFloat).clamp_min(1e-8) / 448;
        auto y = (x.to(at::kFloat) / s).clamp(-448, 448).to(at::kFloat8_e4m3fn);
        return at::_scaled_mm(y, packed.t(), s, scale, {}, {}, at::kBFloat16);
    }
};

inline Tensor rotate(Tensor x, Tensor cosine, Tensor sine) {
    auto parts = x.chunk(2, -1);
    return x * cosine + at::cat({-parts[1], parts[0]}, -1) * sine;
}

struct Layer {
    Tensor input, q, k, v, qnorm, knorm, o, post, scales, keys, values;
    Matrix gate, up, down;

    void load(std::istream& f) {
        input = read_tensor(f, {4096});
        q = read_tensor(f, {4096,4096});
        k = read_tensor(f, {1024,4096});
        v = read_tensor(f, {1024,4096});
        qnorm = read_tensor(f, {128});
        knorm = read_tensor(f, {128});
        o = read_tensor(f, {4096,4096});
        post = read_tensor(f, {4096});
        gate.load(f, 12288, 4096);
        up.load(f, 12288, 4096);
        down.load(f, 4096, 12288);
        scales = read_tensor(f, {28672}, at::kFloat);
        keys = at::empty({1,8,capacity,128}, input.options());
        values = at::empty_like(keys);
    }

    Tensor mlp(Tensor x) const {
        if (x.size(0) > 1) return down.apply(at::silu(gate.apply(x)) * up.apply(x));
        auto tmp = at::empty({12288}, x.options());
        auto y = at::empty_like(x);
        auto error = qd_mlp(x.data_ptr(), gate.rows.data_ptr(), up.rows.data_ptr(), down.rows.data_ptr(),
                            scales.data_ptr<float>(), tmp.data_ptr(), y.data_ptr(),
                            c10::cuda::getCurrentCUDAStream().stream());
        TORCH_CHECK(!error, "MLP launch failed ", error);
        return y;
    }
};

struct Language {
    int unit, image, image_end, tile, tile_end, listen, close, chunk_end, speak, bos;
    Ids chunks, turns, forbidden, special, live, studio, digits;
    int bar;
    std::vector<std::string> vocab;
    std::vector<Layer> layers;
    Tensor inv, embed, norm, head, cosine, sine, banned;
    int pos = 0, prefix = 0;
    double eps;
    std::deque<int> units;

    void load() {
        std::ifstream config("language"), f("weights.bin", std::ios::binary), dictionary("vocab");
        int n, count;
        std::string version;
        config >> version >> n >> count >> eps;
        TORCH_CHECK(config && version == "QD1" && n == 36 && count < 200000 && count > 100000);
        config >> unit >> image >> image_end >> tile >> tile_end >> listen >> close >> chunk_end >> speak >> bos;
        for (auto list : {&chunks, &turns, &forbidden, &special, &live, &studio}) {
            int length;
            config >> length;
            TORCH_CHECK(config && length >= 0 && length <= count);
            list->resize(length);
            for (auto& id : *list) {
                config >> id;
                TORCH_CHECK(config && id >= 0 && id < count);
            }
        }
        banned = at::tensor(forbidden, at::kLong).cuda();
        for (int i=0; i<count; ++i) {
            std::string hex, token;
            TORCH_CHECK(std::getline(dictionary, hex) && hex.size()%2 == 0);
            for (size_t j=0; j<hex.size(); j+=2) token += char(std::stoi(hex.substr(j,2), nullptr, 16));
            vocab.push_back(token);
        }
        auto id_for = [&](std::string token) {
            auto it = std::find(vocab.begin(), vocab.end(), token);
            TORCH_CHECK(it!=vocab.end(), "Missing coordinate token");
            return int(it-vocab.begin());
        };
        bar = id_for("|");
        for (int i=0; i<10; ++i) digits.push_back(id_for(std::to_string(i)));
        inv = read_tensor(f, {64}, at::kFloat);
        embed = read_tensor(f, {count,4096});
        norm = read_tensor(f, {4096});
        head = read_tensor(f, {count,4096});
        layers.resize(n);
        for (auto& layer : layers) layer.load(f);
        TORCH_CHECK(f.peek() == EOF, "Inconsistent weights file");
        auto angles = at::arange(capacity, inv.options()).view({-1,1}) * inv;
        angles = at::cat({angles, angles}, -1);
        cosine = angles.cos().to(at::kBFloat16);
        sine = angles.sin().to(at::kBFloat16);
    }

    Tensor rms(Tensor x, Tensor w) const {
        auto fp = x.to(at::kFloat);
        return w * (fp * at::rsqrt(fp.square().mean(-1,true) + eps)).to(at::kBFloat16);
    }

    Tensor token(int id) const { return embed.narrow(0,id,1); }
    Tensor feed(Tensor x, bool logits = false) {
        const int n = x.size(0), end = pos+n;
        TORCH_CHECK(n && end <= capacity && x.dim() == 2 && x.size(1) == 4096);
        auto co = cosine.narrow(0,pos,n), si = sine.narrow(0,pos,n);
        for (auto& l : layers) {
            auto h = rms(x, l.input);
            auto proj = [&](Tensor w) { return at::linear(h,w).view({1,n,-1,128}).transpose(1,2); };
            auto q = rotate(rms(proj(l.q),l.qnorm),co,si);
            l.keys.narrow(2,pos,n).copy_(rotate(rms(proj(l.k),l.knorm),co,si));
            l.values.narrow(2,pos,n).copy_(proj(l.v));
            // Flash aligns the causal diagonal with the end of the accumulated KV.
            auto y = std::get<0>(at::_flash_attention_forward(q.transpose(1,2),
                l.keys.narrow(2,0,end).transpose(1,2), l.values.narrow(2,0,end).transpose(1,2),
                {}, {}, n, end, 0, true, false));
            x = x + at::linear(y.reshape({n,4096}), l.o);
            x = x + l.mlp(rms(x, l.post));
        }
        pos = end;
        return logits ? at::linear(rms(x.narrow(0,n-1,1),norm),head).flatten() : Tensor();
    }

    void reset(unsigned mode) {
        Ids actions;
        if (mode==6) {
            std::ifstream prompt("actions");
            int id;
            while (prompt >> id) {
                TORCH_CHECK(id>=0 && id<embed.size(0) && actions.size()<512);
                actions.push_back(id);
            }
            TORCH_CHECK(prompt.eof() && !actions.empty(), "Missing or invalid action prompt");
        }
        pos = 0;
        units.clear();
        feed(embed.index_select(0,at::tensor(mode==6 ? actions : mode==1 ? studio : live,at::kLong).cuda()));
        prefix = pos;
    }

    // Only whole committed units may leave the window. Keep the system prefix fixed.
    int finish(int start) {
        units.push_back(pos-start);
        if (pos <= 8000) return 0;
        int drop = 0;
        while (pos-drop > 6500) {
            drop += units.front();
            units.pop_front();
        }
        int keep = pos-prefix-drop;
        auto co = cosine[drop], si = -sine[drop];
        for (auto& l : layers) {
            auto k = rotate(l.keys.narrow(2,prefix+drop,keep),co,si);
            l.keys.narrow(2,prefix,keep).copy_(k);
            l.values.narrow(2,prefix,keep).copy_(l.values.narrow(2,prefix+drop,keep).clone());
        }
        pos -= drop;
        return drop;
    }
};
}
