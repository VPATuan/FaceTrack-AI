import cv2

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QGroupBox
)

from detector.face_detector import FaceDetector
from recognizer.face_recognizer import FaceRecognizer
from collector.data_collector import DataCollector


class MainWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle(
            "Face Recognition System"
        )

        self.setMinimumSize(
            1000,
            700
        )

        # =========================
        # CAMERA
        # =========================

        self.cap = None

        self.timer = QTimer()

        self.timer.timeout.connect(
            self.update_frame
        )

        # =========================
        # AI
        # =========================

        self.detector = FaceDetector()

        self.recognizer = FaceRecognizer()

        self.recognizer_loaded = False

        # =========================
        # UI
        # =========================

        self.create_ui()

    # ==================================================
    # CREATE UI
    # ==================================================

    def create_ui(self):

        central_widget = QWidget()

        self.setCentralWidget(
            central_widget
        )

        main_layout = QHBoxLayout()

        # ==============================================
        # LEFT SIDE - CAMERA
        # ==============================================

        left_layout = QVBoxLayout()

        self.title_label = QLabel(
            "FACE RECOGNITION SYSTEM"
        )

        self.title_label.setAlignment(
            Qt.AlignCenter
        )

        self.title_label.setStyleSheet(
            """
            font-size: 24px;
            font-weight: bold;
            padding: 15px;
            """
        )

        left_layout.addWidget(
            self.title_label
        )

        # Camera screen

        self.camera_label = QLabel()

        self.camera_label.setAlignment(
            Qt.AlignCenter
        )

        self.camera_label.setMinimumSize(
            700,
            500
        )

        self.camera_label.setStyleSheet(
            """
            background-color: #111111;
            border: 2px solid #444444;
            """
        )

        self.camera_label.setText(
            "Camera chưa được bật"
        )

        left_layout.addWidget(
            self.camera_label
        )

        # ==============================================
        # RIGHT SIDE - CONTROL
        # ==============================================

        right_layout = QVBoxLayout()

        # Status group

        status_group = QGroupBox(
            "Recognition Result"
        )

        status_layout = QVBoxLayout()

        self.status_label = QLabel(
            "Status: Ready"
        )

        self.name_label = QLabel(
            "Name: ---"
        )

        self.score_label = QLabel(
            "Similarity: ---"
        )

        self.status_label.setStyleSheet(
            "font-size: 16px;"
        )

        self.name_label.setStyleSheet(
            """
            font-size: 22px;
            font-weight: bold;
            """
        )

        self.score_label.setStyleSheet(
            "font-size: 16px;"
        )

        status_layout.addWidget(
            self.status_label
        )

        status_layout.addWidget(
            self.name_label
        )

        status_layout.addWidget(
            self.score_label
        )

        status_group.setLayout(
            status_layout
        )

        right_layout.addWidget(
            status_group
        )

        # ==============================================
        # RECOGNITION BUTTON
        # ==============================================

        self.start_button = QPushButton(
            "Start Recognition"
        )

        self.start_button.clicked.connect(
            self.start_recognition
        )

        self.stop_button = QPushButton(
            "Stop Camera"
        )

        self.stop_button.clicked.connect(
            self.stop_camera
        )

        right_layout.addWidget(
            self.start_button
        )

        right_layout.addWidget(
            self.stop_button
        )

        # ==============================================
        # DATA COLLECTION
        # ==============================================

        collect_group = QGroupBox(
            "Collect Face Data"
        )

        collect_layout = QVBoxLayout()

        self.name_input = QLineEdit()

        self.name_input.setPlaceholderText(
            "Nhập tên người..."
        )

        self.collect_button = QPushButton(
            "Collect Data"
        )

        self.collect_button.clicked.connect(
            self.start_collection
        )

        collect_layout.addWidget(
            self.name_input
        )

        collect_layout.addWidget(
            self.collect_button
        )

        collect_group.setLayout(
            collect_layout
        )

        right_layout.addWidget(
            collect_group
        )

        # ==============================================
        # EXIT
        # ==============================================

        self.exit_button = QPushButton(
            "Exit"
        )

        self.exit_button.clicked.connect(
            self.close
        )

        right_layout.addWidget(
            self.exit_button
        )

        right_layout.addStretch()

        # ==============================================
        # ADD TO MAIN
        # ==============================================

        main_layout.addLayout(
            left_layout,
            3
        )

        main_layout.addLayout(
            right_layout,
            1
        )

        central_widget.setLayout(
            main_layout
        )

    # ==================================================
    # START RECOGNITION
    # ==================================================

    def start_recognition(self):

        if not self.recognizer_loaded:

            self.status_label.setText(
                "Status: Loading database..."
            )

            QApplication.processEvents()

            self.recognizer.load_known_faces(
                "data/faces"
            )

            if not self.recognizer.known_faces:

                QMessageBox.warning(
                    self,
                    "Database",
                    "Chưa có dữ liệu khuôn mặt."
                )

                self.status_label.setText(
                    "Status: No database"
                )

                return

            self.recognizer_loaded = True

        self.open_camera()

        self.status_label.setText(
            "Status: Recognition running"
        )

    # ==================================================
    # OPEN CAMERA
    # ==================================================

    def open_camera(self):

        if self.cap is not None:
            return

        self.cap = cv2.VideoCapture(0)

        if not self.cap.isOpened():

            QMessageBox.critical(
                self,
                "Camera Error",
                "Không thể mở camera."
            )

            self.cap = None

            return

        self.timer.start(30)

    # ==================================================
    # UPDATE FRAME
    # ==================================================

    def update_frame(self):

        if self.cap is None:
            return

        ret, frame = self.cap.read()

        if not ret:
            return

        faces = self.detector.detect(
            frame
        )

        for face in faces:

            x1, y1, x2, y2 = (
                face["box"]
            )

            confidence = (
                face["confidence"]
            )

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

            face_image = frame[
                y1:y2,
                x1:x2
            ]

            if face_image.size == 0:
                continue

            name, similarity = (
                self.recognizer.recognize(
                    face_image
                )
            )

            # ==========================================
            # DRAW BOX
            # ==========================================

            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )

            # ==========================================
            # DRAW NAME
            # ==========================================

            text = (
                f"{name} "
                f"{similarity:.2f}"
            )

            cv2.putText(
                frame,
                text,
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2
            )

            # ==========================================
            # UPDATE UI
            # ==========================================

            self.name_label.setText(
                f"Name: {name}"
            )

            self.score_label.setText(
                f"Similarity: "
                f"{similarity:.2f}"
            )

            self.status_label.setText(
                "Status: Face detected"
            )

        # ==============================================
        # SHOW FRAME IN QT
        # ==============================================

        frame_rgb = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        height, width, channel = (
            frame_rgb.shape
        )

        bytes_per_line = (
            channel * width
        )

        image = QImage(
            frame_rgb.data,
            width,
            height,
            bytes_per_line,
            QImage.Format_RGB888
        )

        pixmap = QPixmap.fromImage(
            image
        )

        pixmap = pixmap.scaled(
            self.camera_label.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )

        self.camera_label.setPixmap(
            pixmap
        )

    # ==================================================
    # STOP CAMERA
    # ==================================================

    def stop_camera(self):

        self.timer.stop()

        if self.cap is not None:

            self.cap.release()

            self.cap = None

        self.camera_label.clear()

        self.camera_label.setText(
            "Camera đã dừng"
        )

        self.status_label.setText(
            "Status: Camera stopped"
        )

        self.name_label.setText(
            "Name: ---"
        )

        self.score_label.setText(
            "Similarity: ---"
        )

    # ==================================================
    # DATA COLLECTION
    # ==================================================

    def start_collection(self):

        person_name = (
            self.name_input
            .text()
            .strip()
        )

        if person_name == "":

            QMessageBox.warning(
                self,
                "Input Error",
                "Hãy nhập tên người."
            )

            return

        # Tạm dừng timer
        self.timer.stop()

        if self.cap is not None:

            self.cap.release()

            self.cap = None

        # Data collector
        collector = DataCollector(
            output_folder="data/faces",
            save_every=5,
            max_samples=100
        )

        # Hiện tại collector dùng
        # OpenCV camera riêng
        collector.collect_from_camera(
            person_name,
            self.detector
        )

        QMessageBox.information(
            self,
            "Completed",
            f"Đã thu dữ liệu cho {person_name}."
        )

        self.camera_label.clear()

        self.camera_label.setText(
            "Camera đã dừng"
        )

        self.name_input.clear()

        # Database đã thay đổi
        self.recognizer_loaded = False

    # ==================================================
    # CLOSE
    # ==================================================

    def closeEvent(self, event):

        self.stop_camera()

        event.accept()


def run_app():

    app = QApplication([])

    window = MainWindow()

    window.show()

    app.exec()