// Replay the same generated token IDs through the native model at every boundary.
#include "../media.h"
#include <ATen/Parallel.h>
#include <iostream>

using namespace qd;

struct Unit {
    Tensor reference, native, short_audio;
    std::vector<int> ids;
};

float relative(Tensor a, Tensor b) {
    return ((a-b).to(at::kFloat).norm()/b.to(at::kFloat).norm()).item<float>();
}

void run(Language& model, Encoders& enc, std::string name, int period, bool revise) {
    std::string prefix = "/out/"+name+"-"+std::to_string(period);
    std::ifstream records(prefix+".bin", std::ios::binary);
    std::ifstream audio("/out/"+name+"-100.bin", std::ios::binary);
    std::ifstream pcm("/work/media/"+name+".pcm", std::ios::binary);
    std::ifstream png("/work/media/"+name+".png", std::ios::binary);
    TORCH_CHECK(records && pcm && png && (revise || audio));
    enc.reset();
    auto image = enc.image(std::string(std::istreambuf_iterator<char>(png), {}),false)[0];
    std::vector<Unit> units;
    int count = period/100;
    while (pcm.peek()!=EOF) {
        auto ref = read_tensor(records,{67+count,4096},at::kFloat).to(at::kBFloat16);
        int n = 0;
        records.read(reinterpret_cast<char*>(&n),sizeof(n));
        TORCH_CHECK(n>=2 && n<=17);
        std::vector<int> ids(n);
        records.read(reinterpret_cast<char*>(ids.data()), n*sizeof(int));
        TORCH_CHECK(records && ids.back()==model.close);
        std::vector<Tensor> parts{model.token(model.unit),model.token(model.image),image,model.token(model.image_end)};
        for (int j=0; j<count; ++j) {
            std::vector<int16_t> samples(1600);
            pcm.read(reinterpret_cast<char*>(samples.data()),3200);
            TORCH_CHECK(pcm);
            auto block = enc.audio(samples, revise ? j+1 : 1);
            if (!revise || j+1==count) parts.push_back(block);
        }
        auto x = at::cat(parts);
        for (int i : {0,1,66}) TORCH_CHECK(at::equal(ref[i],x[i]));
        auto short_audio = revise ? Tensor() : read_tensor(audio,{count,4096},at::kFloat).to(at::kBFloat16);
        units.push_back({ref,x,short_audio,ids});
    }
    TORCH_CHECK(!units.empty() && records.peek()==EOF && (revise || audio.peek()==EOF));
    std::ofstream out(prefix+(revise ? "-revised.jsonl" : "-paired.jsonl"));
    for (int mask : {0,1,2,3,4}) {
        if (revise && mask!=3) continue;
        model.reset(6);
        int step = 0;
        for (const auto& u : units) {
            int base = model.pos;
            auto v = (mask&1 ? u.native : u.reference).slice(0,0,67);
            auto a = mask==4 ? u.short_audio : (mask&2 ? u.native : u.reference).slice(0,67);
            auto logits = model.feed(at::cat({v,a}),true);
            out << "{\"step\":" << ++step << ",\"arm\":" << mask
                << ",\"listen\":" << logits[model.listen].item<float>()
                << ",\"speak\":" << logits[model.speak].item<float>()
                << ",\"top\":" << logits.argmax().item<int>()
                << ",\"audio_l2\":" << relative(u.native.slice(0,67),u.reference.slice(0,67));
            if (!revise) out << ",\"short_l2\":" << relative(u.native.slice(0,67),u.short_audio);
            out << ",\"vision_l2\":" << relative(u.native.slice(0,2,66),u.reference.slice(0,2,66)) << "}\n";
            auto& ids = u.ids;
            for (size_t j=0; j+2<ids.size(); ++j) model.feed(model.token(ids[j]));
            model.feed(at::cat({model.token(ids[ids.size()-2]),model.token(ids.back())}));
            TORCH_CHECK(model.finish(base)==0);
        }
        TORCH_CHECK(out);
        out.flush();
        std::cout << name << ' ' << period << ' ' << mask << ' ' << step << std::endl;
    }
}

int main(int argc, char** argv) try {
    bool revise = argc==2 && std::string(argv[1])=="revision";
    TORCH_CHECK(argc==1 || revise);
    at::InferenceMode guard;
    at::set_num_threads(4);
    Encoders enc;
    Language model;
    enc.load();
    model.load();
    torch::jit::setGraphExecutorOptimize(false);
    for (int period : {500,1000}) {
        if (revise && period!=500) continue;
        for (auto name : {"search","channel"}) run(model,enc,name,period,revise);
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
