# CPU/GPU Configuration Guide

## Current Device Configuration

The supported API entry point is `api.app:app`.

Current API behavior:

- `api/services/ocr_service.py` constructs `AppSettings(device="cpu")`.
- No current `.env` variable controls the API OCR device.
- `ocr/paddle_engine.py` supports `AppSettings.device` and passes it to PaddleOCR when the installed constructor accepts `device=...`.
- For older PaddleOCR constructor signatures, the fallback uses `use_gpu=settings.device.lower().startswith("gpu")`.

This means GPU support exists at the lower OCR wrapper level, but the supported API path currently runs CPU unless a reviewed code/config change is made.

## CPU Setup

Install dependencies:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Verify Paddle:

```powershell
python -c "import paddle; print('Version:', paddle.__version__); print('CUDA compiled:', paddle.is_compiled_with_cuda()); print('Device:', paddle.get_device())"
```

Expected CPU-only result:

- `CUDA compiled: False`
- `Device: cpu`

Start API:

```powershell
python -m uvicorn api.app:app --host 127.0.0.1 --port 8000
```

Recommended CPU setting:

```text
API_MAX_CONCURRENT_OCR_REQUESTS=1
```

## GPU Prerequisites

Before attempting GPU runtime:

1. Confirm an NVIDIA GPU exists.
2. Confirm a working driver:

```powershell
nvidia-smi
```

3. Confirm active Python:

```powershell
python --version
python -c "import paddle; print(paddle.__version__)"
```

4. Select the official PaddlePaddle GPU package that matches OS, Python version, Paddle version, CUDA, and driver.

Do not assume one universal install command. The repository `requirements.txt` lists `paddlepaddle` without a pinned GPU build.

## Paddle GPU Installation Decision Process

Use the official PaddlePaddle install selector for the target machine.

If the official instructions require replacing the CPU package:

```powershell
python -m pip uninstall paddlepaddle
python -m pip install <matching-paddlepaddle-gpu-package-from-official-paddle-install-selector>
```

Do not keep conflicting CPU/GPU packages unless the official Paddle instructions for that version explicitly allow it.

## Device Verification

Paddle-only checks, no PaddleOCR initialization:

```powershell
nvidia-smi
python -c "import paddle; print(paddle.__version__); print(paddle.is_compiled_with_cuda()); print(paddle.get_device())"
python -c "import paddle; paddle.set_device('gpu:0'); print(paddle.get_device())"
python -c "import paddle; paddle.set_device('gpu:0'); x=paddle.to_tensor([1.0]); print(float(x.numpy()[0]))"
```

Expected GPU-capable result:

- `paddle.is_compiled_with_cuda()` returns `True`.
- `paddle.set_device('gpu:0')` succeeds.
- `paddle.get_device()` reports `gpu:0`.

## Application Configuration

Current API hardcodes CPU here:

```text
api/services/ocr_service.py
AppSettings(..., device="cpu", ...)
```

To make API device selection configurable, add a reviewed code change that reads an explicit safe setting and passes it into `AppSettings.device`. Then restart the API.

Examples of valid low-level device values:

```text
cpu
gpu
gpu:0
gpu:1
```

`gpu:1` requires a second visible GPU.

Changing device does not change the public API response contract.

## Runtime Validation

After switching to GPU:

1. Start API.
2. Open `/api/v1/health/ready`; this should not initialize OCR.
3. Send one small scanned image/PDF request.
4. Watch API logs and `nvidia-smi`.
5. Keep `API_MAX_CONCURRENT_OCR_REQUESTS=1` initially.
6. Increase concurrency only after measuring memory use.

## Fallback to CPU

If GPU initialization fails:

1. Stop API.
2. Restore device setting to `cpu`.
3. If needed, reinstall the CPU Paddle package according to the official Paddle instructions.
4. Verify:

```powershell
python -c "import paddle; print(paddle.is_compiled_with_cuda()); print(paddle.get_device())"
```

5. Restart API.

## Common Failures

| Symptom | Cause | Fix |
| --- | --- | --- |
| `nvidia-smi` missing | No driver/GPU visible | Install/fix NVIDIA driver |
| `is_compiled_with_cuda()` false | CPU Paddle package | Install matching GPU package |
| `paddle.set_device('gpu:0')` fails | CUDA/driver/package mismatch | Match Paddle GPU wheel to environment |
| `gpu:1` fails | No second visible GPU | Use `gpu:0` |
| First OCR request crashes | PaddleOCR/GPU incompatibility or memory | Reduce input/concurrency, verify package |
| Out of memory | GPU memory pressure | Lower concurrency, smaller PDFs/images |

## Limitations

This guide documents the current repository. It does not implement new API GPU configuration. A code change is required before the supported API can select GPU through environment configuration.
