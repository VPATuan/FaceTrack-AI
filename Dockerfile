FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    CUDA_VISIBLE_DEVICES=-1 OMP_NUM_THREADS=2
WORKDIR /app
COPY requirements.txt requirements-ai.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --disable-pip-version-check -r requirements.txt -r requirements-ai.txt \
    && python -m pip check \
    && python -c "import cv2, torch, torchvision, facenet_pytorch; assert torch.version.cuda is None"

RUN groupadd --gid 10001 facetrack \
    && useradd --uid 10001 --gid 10001 --no-create-home facetrack \
    && install -d -m 0700 -o facetrack -g facetrack /app/instance /models
COPY facetrack/ facetrack/
COPY detector/face_detector.py detector/
COPY recognizer/face_recognizer.py recognizer/
COPY migrations/ migrations/

USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "facetrack.docker_local"]
