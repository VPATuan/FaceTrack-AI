import cv2
from facenet_pytorch import MTCNN


class FaceDetector:

    def __init__(self):

        self.model = MTCNN(
            keep_all=True,
            min_face_size=40
        )

    def detect(self, frame):

        # OpenCV dùng BGR
        # MTCNN cần RGB
        rgb_frame = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        boxes, probabilities = self.model.detect(
            rgb_frame
        )

        if boxes is None:
            return []

        faces = []

        for box, probability in zip(
            boxes,
            probabilities
        ):

            if probability is None:
                continue

            x1, y1, x2, y2 = box

            faces.append({
                "box": (
                    int(x1),
                    int(y1),
                    int(x2),
                    int(y2)
                ),
                "confidence": float(probability)
            })

        return faces