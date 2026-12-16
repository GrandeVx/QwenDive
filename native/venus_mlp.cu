// Single-vector Qwen3 MLP for the pinned Venus backbone on GB10.
// All storage and stream ownership stay with the caller.
#include <cuda_bf16.h>
#include <cuda_fp8.h>
#include <cuda_runtime.h>

namespace {
using BF = __nv_bfloat16;
constexpr int Hidden = 4096;
constexpr int Inner = 12288;
constexpr int Threads = 128;

struct alignas(16) BFBlock {
    __nv_bfloat162 pairs[4];
    __device__ float2 pair(int i) const { return __bfloat1622float2(pairs[i]); }
};
struct alignas(8) FPBlock {
    __nv_fp8x2_e4m3 pairs[4];
    __device__ float2 pair(int i) const { return static_cast<float2>(pairs[i]); }
};

__device__ float warp_sum(float total) {
    #pragma unroll
    for (int step = 16; step; step /= 2)
        total += __shfl_down_sync(0xffffffff, total, step);
    return total;
}

// One warp per output. Gate and up reuse the same activation loads.
// Scales are contiguous output-row vectors in gate, up, down order.
template<class W, bool Gated>
__global__ void project(const BFBlock* x, const W* w, const W* up,
                        const float* scales, BF* output) {
    constexpr int Blocks = (Gated ? Hidden : Inner) / 8;
    const int row = (blockIdx.x * Threads + threadIdx.x) / 32;
    const int lane = threadIdx.x % 32;
    float a = 0, b = 0;
    #pragma unroll 2
    for (int i = lane; i < Blocks; i += 32) {
        const auto input = x[i];
        const auto first = w[row * Blocks + i];
        W second;
        if constexpr (Gated) second = up[row * Blocks + i];
        #pragma unroll
        for (int j = 0; j < 4; ++j) {
            const float2 v = input.pair(j);
            const float2 u = first.pair(j);
            a = fmaf(u.x, v.x, a);
            a = fmaf(u.y, v.y, a);
            if constexpr (Gated) {
                const float2 t = second.pair(j);
                b = fmaf(t.x, v.x, b);
                b = fmaf(t.y, v.y, b);
            }
        }
    }
    a = warp_sum(a);
    if constexpr (Gated) b = warp_sum(b);
    if (lane != 0) return;
    if (scales) {
        a *= scales[row];
        if constexpr (Gated) b *= scales[Inner + row];
    }
    if constexpr (Gated) {
        const float g = __bfloat162float(__float2bfloat16(a));
        const BF silu = __float2bfloat16(g / (1.0f + expf(-g)));
        output[row] = __hmul(silu, __float2bfloat16(b));
    } else {
        output[row] = __float2bfloat16(a);
    }
}

template<class W>
int launch(const void* x, const void* gate, const void* up, const void* down,
           const float* scale, BF* tmp, BF* y, cudaStream_t stream) {
    project<W, true><<<Inner * 32 / Threads, Threads, 0, stream>>>(
        static_cast<const BFBlock*>(x), static_cast<const W*>(gate),
        static_cast<const W*>(up), scale, tmp);
    auto status = cudaGetLastError();
    if (status != cudaSuccess) return status;
    project<W, false><<<Hidden * 32 / Threads, Threads, 0, stream>>>(
        reinterpret_cast<const BFBlock*>(tmp), static_cast<const W*>(down),
        nullptr, scale ? scale + 2 * Inner : nullptr, y);
    return cudaGetLastError();
}
}  // namespace

extern "C" int qd_mlp(const void* x, const void* gate, const void* up, const void* down,
                       const float* scales, BF* tmp, BF* y, cudaStream_t stream) {
    return scales ? launch<FPBlock>(x, gate, up, down, scales, tmp, y, stream)
                  : launch<BFBlock>(x, gate, up, down, nullptr, tmp, y, stream);
}
