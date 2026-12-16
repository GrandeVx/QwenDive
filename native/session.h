#pragma once
#include "media.h"
#include <c10/cuda/CUDAGuard.h>
#include <condition_variable>
#include <iostream>
#include <thread>

namespace qd {
using Clock = std::chrono::steady_clock;
inline double ms(Clock::time_point t) {
    return std::chrono::duration<double,std::milli>(Clock::now()-t).count();
}

struct Activity {
    int loud = 0, quiet = 0, voiced = 0, revision = 0;
    bool active = false;
    bool add(const int16_t* pcm) {
        int64_t energy = 0;
        for (int i=0; i<320; ++i) energy += int64_t(pcm[i])*pcm[i];
        if (energy >= 320*200*200) {
            quiet = 0;
            if (++loud>=3 && !active) {
                ++revision;
                active = true;
                voiced = loud;
                return true;
            }
            if (active) ++voiced;
        } else {
            loud = 0;
            if (++quiet>=8) active = false;
        }
        return false;
    }
};

inline std::string escape(const std::string& value) {
    std::string result;
    for (unsigned char c : value) {
        if (c=='"' || c=='\\') result += '\\';
        if (c<32) {
            char code[7];
            std::snprintf(code,sizeof(code),"\\u%04x",c);
            result += code;
        } else result += c;
    }
    return result;
}

struct Picture {
    unsigned id = 0;
    bool detail = false;
    std::shared_ptr<std::string> bytes;
    Tensor features;
    double elapsed = 0;
};

struct Block {
    unsigned seq = 0, frame = 0;
    Activity activity;
    std::shared_ptr<Picture> picture;
    std::vector<int16_t> pcm;
    Tensor feature;
    double elapsed = 0;
};

struct Session {
    Encoders& enc;
    Language& llm;
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<Block> audio, encoded;
    // A unit boundary pins its image. Other frames can replace pending previews.
    std::deque<std::shared_ptr<Picture>> pinned;
    std::shared_ptr<Picture> submitted, latest;
    Block input;
    Activity voice;
    unsigned index = 0, pending = 0, dropped = 0, hits = 0;
    std::atomic<int> revision{0};
    std::atomic<bool> stopped{false};
    int detailed = 0;
    std::thread sound, sight, writer;

    Session(Encoders& e, Language& l, bool studio) : enc(e), llm(l) {
        enc.reset();
        llm.reset(studio);
        c10::cuda::getCurrentCUDAStream().synchronize();
        sound = worker(&Session::encode_audio);
        sight = worker(&Session::encode_video);
        writer = worker(&Session::respond);
    }

    ~Session() {
        {
            std::lock_guard lock(mutex);
            stopped = true;
        }
        changed.notify_all();
        sound.join();
        sight.join();
        writer.join();
    }

    std::thread worker(void (Session::*run)()) {
        return std::thread([this,run] {
            try {
                at::InferenceMode guard;
                torch::jit::setGraphExecutorOptimize(false);
                c10::cuda::CUDAStreamGuard stream(c10::cuda::getStreamFromPool());
                (this->*run)();
                c10::cuda::getCurrentCUDAStream().synchronize();
            } catch (const std::exception& e) {
                std::cerr << "Inference failed: " << e.what() << std::endl;
                std::_Exit(1);
            }
        });
    }

    void video(unsigned id, std::string bytes) {
        std::lock_guard lock(mutex);
        TORCH_CHECK(id==(latest ? latest->id+1 : 1), "Video sequence");
        if (submitted) ++dropped;
        latest = std::make_shared<Picture>(Picture{id,false,std::make_shared<std::string>(std::move(bytes))});
        submitted = latest;
        changed.notify_all();
    }

    void sample(unsigned id, const int16_t* pcm) {
        std::lock_guard lock(mutex);
        TORCH_CHECK(latest && id==index+1 && pending<25, "Invalid audio sequence or queue full");
        if (voice.add(pcm)) revision = voice.revision;
        input.pcm.insert(input.pcm.end(),pcm,pcm+320);
        if (++index%5) return;
        input.seq = index/5;
        input.frame = latest->id;
        input.picture = latest;
        input.activity = voice;
        if (input.seq%5==0) {
            if (!voice.active && voice.voiced>=10 && detailed!=voice.revision) {
                input.picture = std::make_shared<Picture>(Picture{latest->id,true,latest->bytes});
                pinned.push_back(input.picture);
                detailed = voice.revision;
            } else if (submitted) {
                pinned.push_back(std::move(submitted));
            }
        }
        ++pending;
        audio.push_back(std::move(input));
        input = {};
        changed.notify_all();
    }

    void encode_audio() {
        while (true) {
            std::unique_lock lock(mutex);
            changed.wait(lock,[&]{return stopped || !audio.empty();});
            if (stopped) return;
            auto b = std::move(audio.front());
            audio.pop_front();
            lock.unlock();
            auto start = Clock::now();
            b.feature = enc.audio(b.pcm);
            c10::cuda::getCurrentCUDAStream().synchronize();
            b.elapsed = ms(start);
            lock.lock();
            encoded.push_back(std::move(b));
            changed.notify_all();
        }
    }

    void encode_video() {
        std::deque<Picture> cache;
        while (true) {
            std::unique_lock lock(mutex);
            changed.wait(lock,[&]{return stopped || submitted || !pinned.empty();});
            if (stopped) return;
            auto slot = pinned.empty() ? std::move(submitted) : std::move(pinned.front());
            if (!pinned.empty()) pinned.pop_front();
            Picture pic = *slot;
            lock.unlock();
            auto start = Clock::now();
            for (auto& old : cache)
                if (old.detail==pic.detail && *old.bytes==*pic.bytes) pic.features = old.features;
            bool hit = pic.features.defined();
            if (!hit) {
                pic.features = enc.image(*pic.bytes,pic.detail);
                c10::cuda::getCurrentCUDAStream().synchronize();
                cache.push_back(pic);
                if (cache.size()>4) cache.pop_front();
            }
            pic.elapsed = ms(start);
            lock.lock();
            hits += hit;
            *slot = std::move(pic);
            changed.notify_all();
        }
    }

    // Only constrain coordinates after the model has emitted the POINT prefix.
    // A coordinate can never initiate a click or an edit.
    int choose(Tensor logits, const Ids& recent, bool retry, const std::string& body, bool ended) {
        if (body.starts_with("POINT|")) {
            if (ended) return llm.chunk_end;
            size_t sep = body.rfind('|');
            auto part = body.substr(sep+1);
            if (part.size()<=4 && part.find_first_not_of("0123456789")==std::string::npos) {
                Ids choices;
                if (!part.empty()) choices.push_back(sep==5 ? llm.bar : llm.turns.at(0));
                if (part=="100") choices.push_back(llm.digits.front());
                else if (part!="0" && part.size()<3)
                    choices.insert(choices.end(),llm.digits.begin(),llm.digits.end());
                auto scores = logits.index_select(0,at::tensor(choices,at::kLong).cuda());
                return choices[scores.argmax().item<int>()];
            }
        }
        if (retry) logits[llm.speak].add_(5);
        if (logits.argmax().item<int>()==llm.chunk_end) return llm.chunk_end;
        logits.index_fill_(0,llm.banned,-INFINITY);
        if (!recent.empty()) {
            auto ids = at::tensor(recent,at::kLong).cuda();
            logits.index_copy_(0,ids,logits.index_select(0,ids)/1.05);
        }
        return logits.argmax().item<int>();
    }

    void respond() {
        bool pending_turn = false, started = false, speaking = false;
        int seen = 0, decisions = 0, empty = 0, base = llm.pos;
        unsigned committed = 0;
        int written = 0, visual = 0;
        std::vector<Tensor> tail;
        Ids recent;
        std::string body;
        while (true) {
            std::unique_lock lock(mutex);
            changed.wait(lock,[&]{return stopped || !encoded.empty();});
            if (stopped) return;
            Block b = std::move(encoded.front());
            encoded.pop_front();
            bool close = b.seq%5==0;
            if (close) changed.wait(lock,[&]{return stopped || b.picture->features.defined();});
            if (stopped) return;
            Picture pic = *b.picture;
            auto skipped = dropped, cached = hits;
            bool defer = !close && (pending>1 || !pic.features.defined() || latest->id!=pic.id);
            lock.unlock();
            auto a = b.activity;
            bool onset = seen!=a.revision;
            bool interrupted = onset && speaking;
            if (onset) {
                seen = a.revision;
                body.clear();
                pending_turn = true;
                speaking = started = false;
                decisions = empty = 0;
            }
            const char* phase = a.active ? "voice" : pending_turn ? (started ? "answer" : "thinking") : "idle";
            bool forced = a.active || !pending_turn || interrupted || revision!=seen;
            bool listen = true, end = false, retry = false, revoked = false;
            int evicted = 0, count = 0;
            std::string text;
            double prefill = 0, decode = 0;
            if (tail.empty()) {
                base = llm.pos;
                written = 0;
            }
            tail.push_back(b.feature);
            if (!defer) {
                auto start = Clock::now();
                std::vector<Tensor> parts;
                int images = pic.features.size(0);
                if (!written || committed!=pic.id || images*64!=visual) {
                    llm.pos = base;
                    written = 0;
                    committed = pic.id;
                    visual = images*64;
                    parts = {llm.token(llm.unit),llm.token(llm.image),pic.features[0],llm.token(llm.image_end)};
                    for (int i=1; i<images; ++i) {
                        parts.push_back(llm.token(llm.tile));
                        parts.push_back(pic.features[i]);
                        parts.push_back(llm.token(llm.tile_end));
                    }
                }
                parts.insert(parts.end(),tail.begin()+written,tail.end());
                written = tail.size();
                if (close && forced) {
                    parts.push_back(llm.token(llm.listen));
                    parts.push_back(llm.token(llm.close));
                }
                Tensor logits = llm.feed(at::cat(parts),close && !forced);
                c10::cuda::getCurrentCUDAStream().synchronize();
                prefill = ms(start);
                if (close && !forced) {
                    start = Clock::now();
                    retry = ++decisions==4 && !started && a.voiced>=10;
                    int cursor = llm.pos;
                    auto history = recent;
                    for (int j=0; j<8 && revision==seen && !stopped; ++j) {
                        int id = j==7 ? llm.chunk_end : choose(logits,recent,retry && j==0,body+text,end);
                        if (id==llm.listen && speaking) id = llm.bos;
                        listen = id==llm.listen;
                        ++count;
                        if (std::find(llm.chunks.begin(),llm.chunks.end(),id)!=llm.chunks.end()) {
                            llm.feed(at::cat({llm.token(id),llm.token(llm.close)}));
                            break;
                        }
                        end = std::find(llm.turns.begin(),llm.turns.end(),id)!=llm.turns.end();
                        speaking = !end;
                        text += llm.vocab[id];
                        if (!llm.vocab[id].empty()) {
                            recent.push_back(id);
                            if (recent.size()>512) recent.erase(recent.begin());
                        }
                        logits = llm.feed(llm.token(id),true);
                    }
                    if (stopped) return;
                    if (revision!=seen) {
                        llm.pos = cursor;
                        recent = std::move(history);
                        llm.feed(at::cat({llm.token(llm.listen),llm.token(llm.close)}));
                        revoked = interrupted = listen = true;
                        speaking = pending_turn = end = false;
                        text.clear();
                    } else {
                        body += text;
                        started |= !text.empty();
                        empty = text.empty() ? empty+1 : 0;
                        if (!started && decisions<4) end = false;
                        if (end || empty>=6 || decisions>=24) {
                            phase = !started ? "silent" : end ? "idle" : "stalled";
                            pending_turn = speaking = false;
                        } else if (started) phase = "answer";
                    }
                    c10::cuda::getCurrentCUDAStream().synchronize();
                    decode = ms(start);
                }
                if (close) {
                    evicted = llm.finish(base);
                    tail.clear();
                }
            }
            lock.lock();
            --pending;
            lock.unlock();
            std::cout << std::boolalpha << "{\"event\":\"result\",\"session\":1,\"held\":false"
                << ",\"seq\":" << b.seq << ",\"frame\":" << b.frame << ",\"committed_frame\":" << committed
                << ",\"text\":\"" << escape(text) << "\",\"end\":" << end << ",\"listen\":" << listen
                << ",\"unit_closed\":" << close << ",\"deferred\":" << defer << ",\"voice\":" << a.active
                << ",\"phase\":\"" << phase << "\",\"forced_listen\":" << forced << ",\"retry\":" << retry
                << ",\"interrupted\":" << interrupted << ",\"revoked\":" << revoked
                << ",\"audio_tokens\":1,\"image_tokens\":" << visual << ",\"output_tokens\":" << count
                << ",\"context_tokens\":" << llm.pos << ",\"evicted_tokens\":" << evicted
                << ",\"audio_ms\":" << b.elapsed << ",\"vision_ms\":" << pic.elapsed
                << ",\"image_hits\":" << cached << ",\"dropped\":" << skipped
                << ",\"prefill_ms\":" << prefill << ",\"decode_ms\":" << decode << "}" << std::endl;
        }
    }
};
}
