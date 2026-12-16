// Feed the BF16 recording, including all generated IDs, through the installed decoder weights.
#include "n2.h"
#include <ATen/Parallel.h>
#include <iostream>

using namespace qd;

int integer(std::ifstream& tape) {
    int32_t value;
    TORCH_CHECK(tape.read(reinterpret_cast<char*>(&value), sizeof(value)), "Short N1 tape");
    return value;
}

Ids read_ids(std::ifstream& tape, const Language& model, int count) {
    Ids ids;
    for (int j=0; j<count; ++j) {
        int id = integer(tape);
        TORCH_CHECK(id>=0 && id<model.embed.size(0));
        ids.push_back(id);
    }
    return ids;
}

Tensor checked_tokens(std::ifstream& tape, const Language& model, const Ids& ids) {
    auto x = model.embed.index_select(0,at::tensor(ids,at::kLong).cuda());
    TORCH_CHECK(at::equal(x.to(at::kFloat),read_tensor(tape,{int64_t(ids.size()),4096},at::kFloat)),
                "Token embeddings differ");
    return x;
}

int main(int argc, char** argv) try {
    at::InferenceMode guard;
    at::set_num_threads(4);
    std::ifstream tape("/out/history.bin",std::ios::binary);
    std::ofstream out("/out/native.f32",std::ios::binary);
    Language model;
    model.load();
    int prefix = integer(tape);
    TORCH_CHECK(prefix>0 && prefix<512);
    TORCH_CHECK(argc==1 || (argc==2 && std::string(argv[1])=="--n2"));
    std::unique_ptr<TokenProbe> probe;
    if (argc==2) probe = std::make_unique<TokenProbe>(model);
    auto prompt = checked_tokens(tape,model,read_ids(tape,model,prefix));
    model.feed(prompt);
    model.prefix = model.pos;
    for (int step=1; step<=172; ++step) {
        int start = integer(tape), drop = integer(tape), end = integer(tape);
        int retained = integer(tape), count = integer(tape);
        TORCH_CHECK(start==model.pos && count>=2 && count<=17, "Bad history at ",step);
        // IDs precede the multimodal tensor in each record.
        auto ids = read_ids(tape,model,count);
        TORCH_CHECK(ids.back()==model.close);
        auto x = read_tensor(tape,{77,4096},at::kFloat);
        auto prefill = x.to(at::kBFloat16);
        TORCH_CHECK(at::equal(x,prefill.to(at::kFloat)), "Prefill precision differs at ",step);
        auto y = checked_tokens(tape,model,ids);
        auto first = model.feed(prefill,true);
        auto logits = first.to(at::kFloat).cpu().contiguous();
        if (probe) probe->fixed(step,prefill,ids,first);
        else {
            for (int i=0; i<count-2; ++i) model.feed(y.narrow(0,i,1));
            model.feed(y.narrow(0,count-2,2));
        }
        int removed = model.finish(start);
        TORCH_CHECK(removed==drop && model.pos==end && int(model.units.size())==retained,
                    "KV span differs at ",step);
        TORCH_CHECK(out.write(reinterpret_cast<const char*>(logits.data_ptr()),logits.nbytes()));
        if (drop || step%20==0) std::cout << step << " drop=" << drop << " pos=" << end << std::endl;
    }
    TORCH_CHECK(tape.peek()==EOF && out.flush());
    if (probe) {
        for (auto mode : {"free", "visible", "restore"}) probe->generate(prompt,mode);
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
