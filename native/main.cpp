#include "session.h"
#include <ATen/Parallel.h>

int main(int argc, char** argv) try {
    const bool second = argc==2 && std::string(argv[1])=="--sync-dialogue-1s";
    const bool dialogue = second || (argc==2 && std::string(argv[1])=="--sync-dialogue");
    const bool sync_media = dialogue || (argc==2 && std::string(argv[1])=="--sync-media");
    unsigned window = second ? 10 : sync_media ? 5 : 1;
    if (!sync_media && argc!=1) {
        TORCH_CHECK(argc==3 && std::string(argv[1])=="--audio-window" &&
                    std::string(argv[2]).size()==1 && argv[2][0]>='1' && argv[2][0]<='5',
                    "Expected --audio-window 1..5, --sync-media, --sync-dialogue or --sync-dialogue-1s");
        window = argv[2][0]-'0';
    }
    at::InferenceMode guard;
    at::set_num_threads(4);
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    qd::Encoders media;
    qd::Language model;
    media.load();
    model.load();
    torch::jit::setGraphExecutorOptimize(false);
    for (int i=0; i<5; ++i) media.audio(std::vector<int16_t>(1600));
    media.vision.forward({at::zeros({media.height,media.width,3},at::device(at::kCUDA).dtype(at::kByte))});
    c10::cuda::getCurrentCUDAStream().synchronize();
    std::unique_ptr<qd::Session> session;
    std::cout << R"({"event":"hello","version":1,"session":1,"model":"Realtime-Venus-Omni · GB10 native","block_ms":100,"profile_ms":{"live":100,"studio":100,"vision":100,"open":100,"fast":100,"responsive":100,"actions":100},"audio":"pcm16le","image":"png","rate":16000,"max_edge":1280})" << std::endl;
    // Private SSH stdio, three little-endian uint32 fields followed by payload.
    uint32_t header[3];
    while (std::cin.read(reinterpret_cast<char*>(header),sizeof(header))) {
        auto [op,id,len] = header;
        if (op==1 && id<=6 && !len) {
            session.reset();
            session = std::make_unique<qd::Session>(media,model,id,window,sync_media,dialogue);
            std::cout << R"({"event":"ready","session":1,"block_ms":100})" << std::endl;
        } else if (session && op==2 && len && len<=8*1024*1024) {
            std::string bytes(len,'\0');
            TORCH_CHECK(std::cin.read(bytes.data(),len));
            session->video(id,std::move(bytes));
        } else if (session && op==3 && len==640) {
            int16_t pcm[320];
            TORCH_CHECK(std::cin.read(reinterpret_cast<char*>(pcm),len));
            session->sample(id,pcm);
        } else throw std::runtime_error("Invalid native request");
    }
    return std::cin.eof() && !std::cin.gcount() ? 0 : 1;
} catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
