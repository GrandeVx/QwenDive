// Compare the pending audio window to upstream 500 ms audio at each unit close.
#include "../media.h"
#include <ATen/Parallel.h>
#include <iostream>

using namespace qd;

void compare(Encoders& enc, std::string scene, int window) {
    enc.reset();
    std::ifstream records("/out/"+scene+"-500.bin", std::ios::binary);
    std::ifstream pcm("/work/media/"+scene+".pcm", std::ios::binary);
    TORCH_CHECK(records && pcm);
    std::ofstream out("/out/"+scene+"-audio-"+std::to_string(window)+".jsonl");
    int step = 0;
    while (pcm.peek()!=EOF) {
        auto ref = read_tensor(records,{72,4096},at::kFloat).slice(0,67);
        int n = 0;
        records.read(reinterpret_cast<char*>(&n),sizeof(n));
        TORCH_CHECK(n>=2 && n<=17);
        records.ignore(n*sizeof(int));
        std::vector<Tensor> rows;
        for (int j=1; j<=5; ++j) {
            std::vector<int16_t> samples(1600);
            pcm.read(reinterpret_cast<char*>(samples.data()),3200);
            TORCH_CHECK(pcm);
            int k = std::min(j,window);
            auto features = enc.audio(samples,k);
            TORCH_CHECK(enc.length==25*step+5*j);
            rows.resize(j-k);
            for (int i=0; i<k; ++i) rows.push_back(features.narrow(0,i,1));
        }
        auto x = at::cat(rows).to(at::kFloat);
        auto error = ((x-ref).norm()/ref.norm()).item<float>();
        TORCH_CHECK(std::isfinite(error));
        out << "{\"step\":" << ++step << ",\"relative_l2\":" << error << "}\n";
    }
    TORCH_CHECK(out && step>0 && records.peek()==EOF);
    std::cout << scene << " window " << window << " steps " << step << std::endl;
}

int main() try {
    at::InferenceMode guard;
    at::set_num_threads(4);
    Encoders enc;
    enc.load();
    torch::jit::setGraphExecutorOptimize(false);
    for (int window : {1,3,5}) {
        for (auto scene : {"search","channel"}) compare(enc,scene,window);
        // Cross the 30 s PCM slide and speech KV reset without moving the unit boundary.
        for (int j=0; j<140; ++j) {
            auto x = enc.audio(std::vector<int16_t>(1600),std::min(j%5+1,window));
            TORCH_CHECK(at::isfinite(x).all().item<bool>() && enc.length<=enc.max_audio);
        }
        TORCH_CHECK(enc.length<300 && enc.history.numel()<480000);
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
