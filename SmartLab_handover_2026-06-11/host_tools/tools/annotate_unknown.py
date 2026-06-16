import os
import cv2
import requests

UNKNOWN_DIR = "./face-data/unknown_visitors"
FACE_API = "http://192.168.1.100:5000"


def annotate():
    files = sorted([f for f in os.listdir(UNKNOWN_DIR) if f.endswith(".jpg")])
    if not files:
        print("没有待标注的陌生人照片")
        return

    for i, filename in enumerate(files):
        filepath = os.path.join(UNKNOWN_DIR, filename)
        img = cv2.imread(filepath)
        cv2.imshow(f"Unknown [{i+1}/{len(files)}]", img)

        print(f"\n照片 {i+1}/{len(files)}: {filename}")
        name = input("输入姓名注册 (回车跳过, del 删除): ").strip()

        if name and name != "del":
            greeting = input(f"欢迎语 (默认: 欢迎 {name}): ").strip()
            greeting = greeting or f"欢迎 {name}"

            with open(filepath, "rb") as f:
                resp = requests.post(
                    f"{FACE_API}/api/register",
                    data={"name": name, "greeting": greeting},
                    files={"image": (filename, f)},
                )
            print(f"注册结果: {resp.json()}")
            os.remove(filepath)
        elif name == "del":
            os.remove(filepath)
            print("已删除")
        else:
            print("跳过")

        cv2.destroyAllWindows()


if __name__ == "__main__":
    annotate()
