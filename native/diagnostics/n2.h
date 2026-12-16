#pragma once
#include "../language.h"

namespace qd {

// Replay the reference greedy policy with either reference IDs or a fresh trajectory.
// The fixed pass also re-decodes the upstream logits to verify the policy itself.
struct TokenProbe {
    Language& model;
    Tensor banned;
    std::set<int> special;
    Ids recent;
    bool open = false;
    int first_step = 0, first_index = 0, original = 0, alternative = 0;
    std::ifstream policy{"/out/policy.txt"}, raw{"/out/choices.f32", std::ios::binary};
    std::ofstream pairs{"/out/pairs.txt"};
    std::vector<std::pair<Tensor,bool>> inputs;

    explicit TokenProbe(Language& decoder) : model(decoder) {
        auto group = [&]() {
            int n;
            TORCH_CHECK(policy >> n && n>=0 && n<model.embed.size(0));
            Ids ids(n);
            for (auto& id : ids) TORCH_CHECK(policy >> id && id>=0 && id<model.embed.size(0));
            return ids;
        };
        banned = at::tensor(group(),at::kLong).cuda();
        auto excluded = group();
        special.insert(excluded.begin(),excluded.end());
    }

    int choose(Tensor logits, bool trace) {
        int winner = logits.argmax().item<int>();
        int selected = winner;
        if (winner!=model.chunk_end) {
            logits.index_fill_(0,banned,-INFINITY);
            if (!recent.empty()) {
                auto ids = at::tensor(recent,at::kLong).cuda();
                logits.index_copy_(0,ids,logits.index_select(0,ids)/1.05);
            }
            selected = logits.argmax().item<int>();
        }
        if (trace) pairs << ' ' << winner << ' ' << selected;
        return selected;
    }

    int commit(int selected, bool visible=false) {
        if (selected!=model.chunk_end && (visible ? !model.vocab[selected].empty() : !special.count(selected))) {
            recent.push_back(selected);
            if (recent.size()>512) recent.erase(recent.begin());
        }
        return open && selected==model.listen ? model.bos : selected;
    }

    bool terminal(int id) {
        if (std::find(model.chunks.begin(),model.chunks.end(),id)!=model.chunks.end()) return true;
        open = std::find(model.turns.begin(),model.turns.end(),id)==model.turns.end();
        return false;
    }

    void fixed(int step, const Tensor& x, const Ids& ids, Tensor logits) {
        bool forced;
        TORCH_CHECK(policy >> forced);
        inputs.emplace_back(x,forced);
        for (int j=0; j<int(ids.size())-1; ++j) {
            int id = ids[j];
            if (forced || j==15) {
                TORCH_CHECK(id==(forced ? model.listen : model.chunk_end));
            } else {
                auto ref = read_tensor(raw,{model.embed.size(0)},at::kFloat).to(at::kBFloat16);
                pairs << step << ' ' << j << ' ' << open;
                int a = choose(ref,true), b = choose(logits,true);
                int proposal = open && b==model.listen ? model.bos : b;
                pairs << ' ' << proposal << '\n';
                if (!first_step && proposal!=id) {
                    first_step = step;
                    first_index = j;
                    original = a;
                    alternative = b;
                }
                TORCH_CHECK(commit(a)==id, "Policy mismatch at ",step,"/",j);
            }
            if (terminal(id)) {
                TORCH_CHECK(j==int(ids.size())-2);
                model.feed(at::cat({model.token(id),model.token(model.close)}));
            } else {
                logits = model.feed(model.token(id),true);
            }
        }
    }

    void generate(const Tensor& prefix, const std::string& mode) {
        std::ofstream generated("/out/"+mode+".txt");
        TORCH_CHECK(raw.peek()==EOF && pairs.flush());
        model.pos = 0;
        model.units.clear();
        model.feed(prefix);
        recent.clear();
        open = false;
        int step = 0;
        for (const auto& [x,forced] : inputs) {
            ++step;
            int base = model.pos;
            auto logits = model.feed(x,true);
            for (int j=0; j<16; ++j) {
                int id = forced ? model.listen : model.chunk_end;
                if (!forced && j<15) {
                    int selected = choose(logits,false);
                    if (mode=="restore" && step==first_step && j==first_index) {
                        TORCH_CHECK(selected==alternative, "Diverged before intervention");
                        selected = original;
                    }
                    id = commit(selected,mode=="visible");
                }
                generated << id << ' ';
                if (terminal(id)) {
                    model.feed(at::cat({model.token(id),model.token(model.close)}));
                    break;
                }
                logits = model.feed(model.token(id),true);
            }
            generated << model.close << ' ' << model.finish(base) << ' ' << model.pos << '\n';
        }
        TORCH_CHECK(generated.flush());
    }
};
}
