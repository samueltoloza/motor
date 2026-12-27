FROM python:3.14-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends libglfw3 xvfb xauth libvulkan1 mesa-vulkan-drivers libgl1 libx11-6 libxext6 libxrandr2 libxi6 libxcursor1 libxinerama1 && mkdir -m 700 /tmp/runtime
ENV XDG_RUNTIME_DIR=/tmp/runtime
RUN python -m pip install --only-binary=:all: "wgpu>=0.31,<0.32" "glfw>=2.7,<3" "numpy>=2.4,<3" "cryptography>=46,<52" "soundfile>=0.14,<0.15" "babel>=2.19,<3" "lupa>=2.9,<3" "wasmtime>=51,<52" pytest hatchling
WORKDIR /motor
COPY pyproject.toml README.md LICENSE ./
COPY src/engine ./src/engine
COPY games ./games
COPY benchmarks/_escena_pared.py benchmarks/_verificar_texto.py ./benchmarks/
COPY benchmarks/phase35_platform.py ./benchmarks/
COPY tests ./tests
RUN python -m pip wheel --no-deps --no-build-isolation -w /wheels . && python -m pip install --no-deps /wheels/*.whl
WORKDIR /tmp
RUN python -I -m games.plataformas.jugar_valle
WORKDIR /motor
CMD ["xvfb-run","-a","-s","-screen 0 1280x1024x24 -nolisten tcp -noreset","python","-m","pytest","tests/test_phase35.py","tests/test_phase36.py","tests/test_phase37.py","tests/test_rhi_v1.py::TestRenderOffscreen","tests/test_phase34.py","--hardware","--capture=tee-sys","-ra","--tb=short"]
