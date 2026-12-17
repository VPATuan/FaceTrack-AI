from hashlib import file_digest
from pathlib import Path

from .recognition import FaceError

VGGFACE2_SHA256 = "281cebca8662831adb987a874bdcb36e73f5b1c6dc5ee5878f305e985625d99b"


def load_desktop_models(checkpoint):
    path = Path(checkpoint)
    if not path.is_file():
        raise FaceError("AI_UNAVAILABLE", "Thiếu trọng số VGGFace2 trên máy chủ.", 503)

    import cv2
    import numpy as np
    import torch
    from facenet_pytorch import InceptionResnetV1, fixed_image_standardization
    from PIL import Image
    from detector.face_detector import FaceDetector
    from recognizer.face_recognizer import FaceRecognizer

    class LocalFaceRecognizer(FaceRecognizer):
        def __init__(self):
            self.device = torch.device("cpu")
            # VGGFace2's checkpoint includes its 8631-class logits layer.
            self.model = InceptionResnetV1(classify=True, num_classes=8631)
            with path.open("rb") as checkpoint_file:
                if file_digest(checkpoint_file, "sha256").hexdigest() != VGGFACE2_SHA256:
                    raise FaceError("AI_UNAVAILABLE", "Trọng số VGGFace2 không đúng bản đã xác minh.", 503)
                checkpoint_file.seek(0)
                self.model.load_state_dict(torch.load(checkpoint_file, map_location="cpu", weights_only=True))
            self.model.classify = False
            self.model.eval()

        def get_embeddings(self, faces):
            # Match FaceRecognizer.get_embedding preprocessing and BGR input.
            tensors = []
            for face in faces:
                rgb = cv2.cvtColor(face, cv2.COLOR_BGR2RGB)
                image = np.array(Image.fromarray(rgb).resize((160, 160)))
                tensor = torch.from_numpy(image).float().permute(2, 0, 1)
                tensors.append(fixed_image_standardization(tensor))
            with torch.no_grad():
                return self.model(torch.stack(tensors).to(self.device)).cpu().numpy()

    # One inference runs at a time. Bound Torch's intra-op use on the web worker.
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    return FaceDetector(), LocalFaceRecognizer()
