import requests
import sys
import cv2

FACE_API = "http://192.168.1.100:5000"


def register_from_camera(name, greeting=None):
    cap = cv2.VideoCapture(0)
    print(f"请将 {name} 的脸对准摄像头，按空格拍照，按 q 退出")

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        cv2.imshow("Register Face", frame)
        key = cv2.waitKey(1)

        if key == ord(" "):
            _, img_encoded = cv2.imencode(".jpg", frame)
            data = {"name": name}
            if greeting:
                data["greeting"] = greeting
            resp = requests.post(
                f"{FACE_API}/api/register",
                data=data,
                files={"image": ("face.jpg", img_encoded.tobytes())},
            )
            print(f"注册结果: {resp.json()}")
            break
        elif key == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


def register_from_file(name, image_path, greeting=None):
    with open(image_path, "rb") as f:
        data = {"name": name}
        if greeting:
            data["greeting"] = greeting
        resp = requests.post(
            f"{FACE_API}/api/register",
            data=data,
            files={"image": (image_path, f)},
        )
        print(f"注册结果: {resp.json()}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法:")
        print("  python register_face.py <姓名> --camera [欢迎语]")
        print("  python register_face.py <姓名> <图片路径> [欢迎语]")
        sys.exit(1)

    name = sys.argv[1]
    if sys.argv[2] == "--camera":
        greeting = sys.argv[3] if len(sys.argv) > 3 else None
        register_from_camera(name, greeting)
    else:
        image_path = sys.argv[2]
        greeting = sys.argv[3] if len(sys.argv) > 3 else None
        register_from_file(name, image_path, greeting)
