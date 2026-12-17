import os

import cv2
import numpy as np
import torch

from PIL import Image
from facenet_pytorch import (
    InceptionResnetV1,
    fixed_image_standardization
)


class FaceRecognizer:

    def __init__(self):

        # Chọn CPU hoặc GPU
        self.device = torch.device(
            "cuda"
            if torch.cuda.is_available()
            else "cpu"
        )

        print(
            f"Recognition device: {self.device}"
        )

        # Load model pretrained
        self.model = InceptionResnetV1(
            pretrained="vggface2"
        ).eval().to(self.device)

        # Database embedding
        self.known_faces = {}

    def get_embedding(self, face_image):

        # OpenCV BGR -> RGB
        if len(face_image.shape) == 3:

            face_image = cv2.cvtColor(
                face_image,
                cv2.COLOR_BGR2RGB
            )

        # PIL
        image = Image.fromarray(
            face_image
        )

        # Resize
        image = image.resize(
            (160, 160)
        )

        # numpy
        image = np.array(
            image
        )

        # Tensor
        tensor = torch.from_numpy(
            image
        ).float()

        # HWC -> CHW
        tensor = tensor.permute(
            2,
            0,
            1
        )

        # Chuẩn hóa theo facenet-pytorch
        tensor = fixed_image_standardization(
            tensor
        )

        # Thêm batch dimension
        tensor = tensor.unsqueeze(0)

        tensor = tensor.to(
            self.device
        )

        # Inference
        with torch.no_grad():

            embedding = self.model(
                tensor
            )

        # CPU
        embedding = (
            embedding
            .cpu()
            .numpy()[0]
        )

        # Normalize embedding
        norm = np.linalg.norm(
            embedding
        )

        if norm > 0:

            embedding = (
                embedding / norm
            )

        return embedding

    def load_known_faces(
        self,
        folder="data/faces"
    ):

        if not os.path.exists(folder):

            print(
                "Chưa có thư mục dữ liệu:"
            )

            print(folder)

            return

        self.known_faces = {}

        # Duyệt từng người
        for person_name in os.listdir(
            folder
        ):

            person_folder = os.path.join(
                folder,
                person_name
            )

            if not os.path.isdir(
                person_folder
            ):
                continue

            embeddings = []

            # Duyệt ảnh
            for filename in os.listdir(
                person_folder
            ):

                image_path = os.path.join(
                    person_folder,
                    filename
                )

                try:

                    image = Image.open(
                        image_path
                    ).convert("RGB")

                    image = np.array(
                        image
                    )

                    embedding = (
                        self.get_embedding(
                            image
                        )
                    )

                    embeddings.append(
                        embedding
                    )

                except Exception as e:

                    print(
                        f"Lỗi đọc "
                        f"{image_path}: {e}"
                    )

            if len(embeddings) == 0:
                continue

            # Lấy embedding trung bình
            mean_embedding = np.mean(
                embeddings,
                axis=0
            )

            # Normalize
            norm = np.linalg.norm(
                mean_embedding
            )

            if norm > 0:

                mean_embedding = (
                    mean_embedding / norm
                )

            self.known_faces[
                person_name
            ] = mean_embedding

            print(
                f"Đã load: "
                f"{person_name} "
                f"({len(embeddings)} samples)"
            )

    def recognize(
        self,
        face_image
    ):

        if not self.known_faces:

            return "Unknown", 0.0

        # Embedding của khuôn mặt hiện tại
        embedding = (
            self.get_embedding(
                face_image
            )
        )

        best_name = "Unknown"
        best_similarity = -1.0

        # So sánh với database
        for (
            name,
            known_embedding
        ) in self.known_faces.items():

            similarity = np.dot(
                embedding,
                known_embedding
            )

            if similarity > best_similarity:

                best_similarity = (
                    similarity
                )

                best_name = name

        # Ngưỡng nhận diện
        threshold = 0.60

        if best_similarity < threshold:

            best_name = "Unknown"

        return (
            best_name,
            float(best_similarity)
        )