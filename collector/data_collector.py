import os
import cv2


class DataCollector:

    def __init__(
        self,
        output_folder="data/faces",
        save_every=5,
        max_samples=100
    ):

        self.output_folder = output_folder
        self.save_every = save_every
        self.max_samples = max_samples

    def collect_from_camera(
        self,
        person_name,
        detector
    ):

        # Tạo folder cho người này
        person_folder = os.path.join(
            self.output_folder,
            person_name
        )

        os.makedirs(
            person_folder,
            exist_ok=True
        )

        # Mở camera
        cap = cv2.VideoCapture(0)

        if not cap.isOpened():

            raise RuntimeError(
                "Không thể mở camera"
            )

        frame_count = 0
        saved_count = 0

        print()
        print("================================")
        print("BẮT ĐẦU THU DỮ LIỆU")
        print(f"Người: {person_name}")
        print("Nhấn Q để dừng")
        print("================================")
        print()

        while True:

            ret, frame = cap.read()

            if not ret:
                break

            frame_count += 1

            # Phát hiện khuôn mặt
            faces = detector.detect(frame)

            # Chỉ xử lý khi phát hiện face
            if len(faces) > 0:

                # Chọn khuôn mặt lớn nhất
                largest_face = max(
                    faces,
                    key=lambda f:
                    (
                        f["box"][2] - f["box"][0]
                    )
                    *
                    (
                        f["box"][3] - f["box"][1]
                    )
                )

                x1, y1, x2, y2 = (
                    largest_face["box"]
                )

                confidence = (
                    largest_face["confidence"]
                )

                # Giới hạn tọa độ
                x1 = max(0, x1)
                y1 = max(0, y1)

                x2 = min(
                    frame.shape[1],
                    x2
                )

                y2 = min(
                    frame.shape[0],
                    y2
                )

                # Cắt khuôn mặt
                face_image = frame[
                    y1:y2,
                    x1:x2
                ]

                # Kiểm tra ảnh
                if (
                    face_image.size > 0
                    and confidence > 0.9
                ):

                    # Lưu mỗi N frame
                    if (
                        frame_count
                        % self.save_every
                        == 0
                    ):

                        filename = os.path.join(
                            person_folder,
                            f"{saved_count:04d}.jpg"
                        )

                        cv2.imwrite(
                            filename,
                            face_image
                        )

                        saved_count += 1

                # Vẽ bounding box
                cv2.rectangle(
                    frame,
                    (x1, y1),
                    (x2, y2),
                    (0, 255, 0),
                    2
                )

                cv2.putText(
                    frame,
                    f"Face: {confidence:.2f}",
                    (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 255, 0),
                    2
                )

            # Hiển thị số ảnh đã lưu
            cv2.putText(
                frame,
                f"Samples: {saved_count}/{self.max_samples}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                1,
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                "Press Q to stop",
                (20, 80),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 255),
                2
            )

            cv2.imshow(
                "Data Collection",
                frame
            )

            # Nhấn Q
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):
                break

            # Đủ dữ liệu
            if saved_count >= self.max_samples:
                break

        cap.release()

        cv2.destroyAllWindows()

        print()
        print("================================")
        print("ĐÃ THU XONG DỮ LIỆU")
        print(f"Person: {person_name}")
        print(f"Samples: {saved_count}")
        print("================================")