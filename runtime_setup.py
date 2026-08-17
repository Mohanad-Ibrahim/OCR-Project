import ctypes
import os
import sys
from pathlib import Path


DLL_DIRECTORY_HANDLES = []
CUDA_DLL_HANDLES: list[ctypes.CDLL] = []
_RUNTIME_CONFIGURED = False

# ترتيب التحميل مهم: cudart أولاً، ثم cublasLt قبل cublas الذي يعتمد عليه.
CUDA_DLL_PATTERNS = ("cudart64_*.dll", "cublasLt64_*.dll", "cublas64_*.dll")


def normalize_paddle_device(device: str) -> str:
    normalized = (device or "cpu").strip().lower()
    return "gpu:0" if normalized == "gpu" else normalized


def find_cuda_dll_directories(site_packages: Path) -> list[Path]:
    """يجمع مجلدات DLL الخاصة بـCUDA أياً كانت نسختها أو طريقة تحزيمها.

    عجلات CUDA 13 تضع كل المكتبات في nvidia/cu13/bin/x86_64، بينما عجلات
    CUDA 11 و12 تفصل كل مكوّن في مجلد مستقل مثل nvidia/cuda_runtime/bin.
    ربط المسار بنسخة واحدة يجعل المشروع يعمل على جهاز واحد فقط.
    """
    nvidia_root = site_packages / "nvidia"
    if not nvidia_root.is_dir():
        return []

    directories: list[Path] = []
    for pattern in ("cu*/bin/x86_64", "*/bin"):
        for candidate in sorted(nvidia_root.glob(pattern)):
            if candidate.is_dir() and candidate not in directories:
                directories.append(candidate)

    return directories


def _paddle_can_reach_gpu() -> bool:
    try:
        import paddle

        return (
            bool(paddle.device.is_compiled_with_cuda())
            and paddle.device.cuda.device_count() > 0
        )
    except Exception:
        return False


def configure_paddle_runtime(device: str) -> str:
    global _RUNTIME_CONFIGURED

    normalized_device = normalize_paddle_device(device)
    if os.name != "nt" or not normalized_device.startswith("gpu"):
        return normalized_device
    if _RUNTIME_CONFIGURED:
        return normalized_device

    site_packages = Path(sys.prefix) / "Lib" / "site-packages"
    cuda_dll_dirs = find_cuda_dll_directories(site_packages)

    if not cuda_dll_dirs:
        # بعض إصدارات paddlepaddle-gpu تحزم مكتبات CUDA داخل حزمة paddle نفسها أو
        # تعتمد على تثبيت CUDA على مستوى النظام، فلا نفشل إلا إذا كان Paddle عاجزاً
        # فعلياً عن الوصول إلى كرت الشاشة.
        if _paddle_can_reach_gpu():
            _RUNTIME_CONFIGURED = True
            return normalized_device

        raise RuntimeError(
            "No CUDA runtime was found for the Paddle GPU device. Looked under "
            f"{site_packages / 'nvidia'}. Install a GPU build of paddlepaddle-gpu, "
            "or start the OCR service with OCR_DEVICE=cpu."
        )

    for directory in cuda_dll_dirs:
        # يبقي مجلد CUDA ضمن مسارات البحث عن DLL طوال تشغيل البرنامج.
        DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(directory)))

    loaded_names: set[str] = set()
    for pattern in CUDA_DLL_PATTERNS:
        for directory in cuda_dll_dirs:
            for dll_path in sorted(directory.glob(pattern)):
                if dll_path.name.lower() in loaded_names:
                    continue

                # الاحتفاظ بالـhandle يمنع تحرير المكتبة أثناء تشغيل البرنامج.
                CUDA_DLL_HANDLES.append(ctypes.WinDLL(str(dll_path)))
                loaded_names.add(dll_path.name.lower())

    if not any(name.startswith("cudart64_") for name in loaded_names):
        raise RuntimeError(
            "The CUDA runtime library (cudart64_*.dll) was not found in: "
            + ", ".join(str(directory) for directory in cuda_dll_dirs)
        )

    _RUNTIME_CONFIGURED = True
    return normalized_device
