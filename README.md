# Air Mouse (Hand Gesture Control)

Control your Windows laptop mouse, clicks, scrolling, system volume, and presentation slides using hand gestures through your webcam.

## Tech Stack
- Python 3.11
- OpenCV (`opencv-python`)
- MediaPipe (`mediapipe==0.10.21`)
- PyAutoGUI (`pyautogui`)

## Features
- **Compact Streamer Corner Cam** (1280×720 wide capture, 384×216 always-on-top window)
- **Full-frame mapping** with smooth cursor movement
- **MOUSE Mode (`m`)**
  - Index finger move → move cursor
  - Thumb + Index pinch → Left click (one click per pinch, cursor frozen while pinching)
  - Thumb + Middle pinch → Right click
  - Index + Middle up (ring & pinky down) → Scroll up/down
- **VOLUME Mode (`v`)**
  - Spread thumb + index wide → Volume up
  - Bring thumb + index close → Volume down
- **PRESENTATION Mode (`p`)**
  - Swipe right → Next slide (`Right` arrow)
  - Swipe left → Previous slide (`Left` arrow)
- **Pause:** Closed fist pauses everything in any mode
- **Quit:** Press `q` on the camera window, click `X`, or press **`Ctrl + Shift + Q`** globally from any app

## Setup & Run (Windows)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python air_mouse.py
```

Or double-click `Start_Air_Mouse.bat` to run silently in the background (no console window).
