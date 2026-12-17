import cv2


class Camera:

    def __init__(self, camera_id=0):
        self.camera_id = camera_id
        self.cap = None

    def open(self):

        self.cap = cv2.VideoCapture(self.camera_id)

        if not self.cap.isOpened():
            raise RuntimeError("Không thể mở camera")

    def read(self):

        if self.cap is None:
            raise RuntimeError("Camera chưa được mở")

        ret, frame = self.cap.read()

        if not ret:
            return None

        return frame

    def release(self):

        if self.cap is not None:
            self.cap.release()
            self.cap = None