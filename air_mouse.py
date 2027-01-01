import ctypes
import math
import time
import cv2
import mediapipe as mp
import pyautogui

# Windows API helper for global background hotkey (Ctrl + Shift + Q to quit)
user32 = ctypes.windll.user32


def is_global_quit_pressed():
    # Works even when another app (Chrome, VS Code, PPT) is focused
    ctrl = user32.GetAsyncKeyState(0x11) & 0x8000
    shift = user32.GetAsyncKeyState(0x10) & 0x8000
    q_key = user32.GetAsyncKeyState(0x51) & 0x8000
    return bool(ctrl and shift and q_key)

# Disable PyAutoGUI's default pause for smoother movement
pyautogui.PAUSE = 0
screen_w, screen_h = pyautogui.size()

# Movement settings
SMOOTHING = 5       # Higher = smoother, slower
prev_x, prev_y = pyautogui.position()

# Pinch settings (relative to hand size)
PINCH_ON = 0.28     # Close below this ratio -> trigger click
PINCH_OFF = 0.40    # Open above this ratio -> allow next click
left_pinched = False
right_pinched = False
click_text = ""
click_text_until = 0

# Scroll & app mode settings
SCROLL_DEADZONE = 6   # Ignore tiny hand jitter (pixels)
SCROLL_SPEED = 10     # Scroll strength on Windows (higher = faster)
scroll_prev_y = None
app_mode = "MOUSE"    # Switch with keys: m=MOUSE, v=VOLUME, p=PRESENTATION
sub_mode = "MOVE"     # Inside MOUSE: MOVE / SCROLL / PAUSED

# Volume mode settings (thumb-index gap relative to hand size)
VOL_DOWN_MAX = 0.45   # Closer than this -> volume down
VOL_UP_MIN = 0.85     # Wider than this -> volume up
VOLUME_DELAY = 0.15   # Seconds between volume key presses
last_volume_time = 0

# Presentation mode settings (quick swipe left/right)
SWIPE_DIST = 0.16     # Fraction of camera width for a swipe
SWIPE_WINDOW = 0.25   # Max seconds for the swipe motion
SWIPE_COOLDOWN = 0.80 # Seconds before next swipe allowed
swipe_ref_x = None
swipe_ref_time = 0
swipe_cooldown_until = 0


def map_value(val, in_min, in_max, out_min, out_max):
    # Clamp input, then scale to screen range
    val = max(in_min, min(in_max, val))
    return out_min + (val - in_min) * (out_max - out_min) / (in_max - in_min)


def pixel_dist(p1, p2, w, h):
    # Distance between two landmarks in pixels
    return math.hypot((p1.x - p2.x) * w, (p1.y - p2.y) * h)


def is_finger_up(lm, tip_id, pip_id, wrist, w, h):
    # Finger is up when tip is farther from wrist than middle joint (works tilted too)
    return pixel_dist(lm[tip_id], wrist, w, h) > pixel_dist(lm[pip_id], wrist, w, h) * 1.12


# Set up MediaPipe hand detection
mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils
hands = mp_hands.Hands(
    max_num_hands=1,
    min_detection_confidence=0.6,
    min_tracking_confidence=0.6,
)

# Open the default webcam and request a wider 16:9 view (720p)
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

if not cap.isOpened():
    print("Error: Could not open webcam.")
    raise SystemExit(1)

# Keep capture wide (1280x720), display as compact streamer corner cam
cam_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
cam_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
win_w = 384
win_h = int(win_w * cam_h / cam_w) if cam_w > 0 else 216
cv2.namedWindow("Air Mouse", cv2.WINDOW_NORMAL)
cv2.resizeWindow("Air Mouse", win_w, win_h)
cv2.moveWindow("Air Mouse", screen_w - win_w - 20, screen_h - win_h - 70)
cv2.setWindowProperty("Air Mouse", cv2.WND_PROP_TOPMOST, 1)

print(f"Air Mouse - Step 5 running (cam {cam_w}x{cam_h}, win {win_w}x{win_h}).")
print("Keys: m=MOUSE | v=VOLUME | p=PRESENTATION | q=QUIT")

while True:
    success, frame = cap.read()
    if not success:
        print("Error: Failed to read frame from webcam.")
        break

    # Flip frame horizontally for a mirror view
    frame = cv2.flip(frame, 1)
    frame_h, frame_w, _ = frame.shape
    now = time.time()

    # Convert BGR (OpenCV) to RGB (MediaPipe)
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = hands.process(rgb_frame)

    # Detect hand and run the active app mode
    if results.multi_hand_landmarks:
        for hand_landmarks in results.multi_hand_landmarks:
            mp_draw.draw_landmarks(
                frame,
                hand_landmarks,
                mp_hands.HAND_CONNECTIONS,
            )

            lm = hand_landmarks.landmark
            wrist = lm[0]
            thumb_tip = lm[4]
            index_tip = lm[8]
            middle_mcp = lm[9]
            middle_tip = lm[12]

            # Hand size reference (wrist to middle knuckle)
            hand_size = pixel_dist(wrist, middle_mcp, frame_w, frame_h)
            if hand_size < 1:
                continue

            # Check which of the 4 main fingers are up
            index_up = is_finger_up(lm, 8, 6, wrist, frame_w, frame_h)
            middle_up = is_finger_up(lm, 12, 10, wrist, frame_w, frame_h)
            ring_up = is_finger_up(lm, 16, 14, wrist, frame_w, frame_h)
            pinky_up = is_finger_up(lm, 20, 18, wrist, frame_w, frame_h)
            is_fist = not index_up and not middle_up and not ring_up and not pinky_up

            # Fingertip pixel coordinates
            fx = int(index_tip.x * frame_w)
            fy = int(index_tip.y * frame_h)
            tx = int(thumb_tip.x * frame_w)
            ty = int(thumb_tip.y * frame_h)
            midx = int(middle_tip.x * frame_w)
            midy = int(middle_tip.y * frame_h)

            # Closed fist pauses EVERYTHING in every mode
            if is_fist:
                sub_mode = "PAUSED"
                left_pinched = False
                right_pinched = False
                scroll_prev_y = None
                swipe_ref_x = None
                prev_x, prev_y = pyautogui.position()

            # ---- VOLUME MODE (thumb-index distance -> volume keys) ----
            elif app_mode == "VOLUME":
                sub_mode = "ACTIVE"
                scroll_prev_y = None
                swipe_ref_x = None
                prev_x, prev_y = pyautogui.position()

                vol_ratio = pixel_dist(thumb_tip, index_tip, frame_w, frame_h) / hand_size
                if vol_ratio > VOL_UP_MIN:
                    vol_color = (0, 255, 0)
                    if now - last_volume_time > VOLUME_DELAY:
                        pyautogui.press("volumeup")
                        last_volume_time = now
                        click_text = "VOL UP"
                        click_text_until = now + 0.3
                elif vol_ratio < VOL_DOWN_MAX:
                    vol_color = (0, 0, 255)
                    if now - last_volume_time > VOLUME_DELAY:
                        pyautogui.press("volumedown")
                        last_volume_time = now
                        click_text = "VOL DOWN"
                        click_text_until = now + 0.3
                else:
                    vol_color = (0, 255, 255)

                # Draw line and simple gap bar
                cv2.circle(frame, (tx, ty), 10, vol_color, cv2.FILLED)
                cv2.circle(frame, (fx, fy), 10, vol_color, cv2.FILLED)
                cv2.line(frame, (tx, ty), (fx, fy), vol_color, 4)

                bar_fill = int(map_value(vol_ratio, 0.25, 1.15, 0, 300))
                cv2.rectangle(frame, (20, frame_h - 55), (320, frame_h - 25), (255, 255, 255), 3)
                cv2.rectangle(frame, (20, frame_h - 55), (20 + bar_fill, frame_h - 25), vol_color, cv2.FILLED)

            # ---- PRESENTATION MODE (quick swipe left/right -> arrow keys) ----
            elif app_mode == "PRESENTATION":
                sub_mode = "ACTIVE"
                scroll_prev_y = None
                prev_x, prev_y = pyautogui.position()

                palm_x = middle_mcp.x
                px = int(palm_x * frame_w)
                py = int(middle_mcp.y * frame_h)
                cv2.circle(frame, (px, py), 14, (255, 180, 0), cv2.FILLED)

                if swipe_ref_x is None or (now - swipe_ref_time) > SWIPE_WINDOW:
                    swipe_ref_x = palm_x
                    swipe_ref_time = now
                elif now >= swipe_cooldown_until:
                    dx = palm_x - swipe_ref_x
                    if dx > SWIPE_DIST:
                        pyautogui.press("right")
                        click_text = "NEXT SLIDE"
                        click_text_until = now + 0.8
                        swipe_cooldown_until = now + SWIPE_COOLDOWN
                        swipe_ref_x = palm_x
                        swipe_ref_time = now
                    elif dx < -SWIPE_DIST:
                        pyautogui.press("left")
                        click_text = "PREV SLIDE"
                        click_text_until = now + 0.8
                        swipe_cooldown_until = now + SWIPE_COOLDOWN
                        swipe_ref_x = palm_x
                        swipe_ref_time = now

            # ---- MOUSE MODE (Steps 2-4: move, pinch click, scroll) ----
            elif index_up and middle_up and not ring_up and not pinky_up:
                sub_mode = "SCROLL"
                left_pinched = False
                right_pinched = False
                swipe_ref_x = None
                prev_x, prev_y = pyautogui.position()

                cv2.circle(frame, (fx, fy), 10, (255, 255, 0), cv2.FILLED)
                cv2.circle(frame, (midx, midy), 10, (255, 255, 0), cv2.FILLED)
                cv2.line(frame, (fx, fy), (midx, midy), (255, 255, 0), 3)

                scroll_y = (fy + midy) / 2
                if scroll_prev_y is not None:
                    dy = scroll_prev_y - scroll_y  # Up = positive (scroll up)
                    if abs(dy) > SCROLL_DEADZONE:
                        amount = int(max(-600, min(600, dy * SCROLL_SPEED)))
                        pyautogui.scroll(amount)
                        scroll_prev_y = scroll_y
                else:
                    scroll_prev_y = scroll_y

            else:
                sub_mode = "MOVE"
                scroll_prev_y = None
                swipe_ref_x = None

                # Pinch distances scaled by hand size (works near & far)
                left_ratio = pixel_dist(thumb_tip, index_tip, frame_w, frame_h) / hand_size
                right_ratio = pixel_dist(thumb_tip, middle_tip, frame_w, frame_h) / hand_size

                # Left click: thumb + index pinch (latch until fingers open)
                if left_ratio < PINCH_ON and not left_pinched and not right_pinched:
                    pyautogui.click(button="left")
                    left_pinched = True
                    click_text = "LEFT CLICK"
                    click_text_until = now + 0.6
                elif left_ratio > PINCH_OFF:
                    left_pinched = False

                # Right click: thumb + middle pinch (latch until fingers open)
                if right_ratio < PINCH_ON and not right_pinched and not left_pinched:
                    pyautogui.click(button="right")
                    right_pinched = True
                    click_text = "RIGHT CLICK"
                    click_text_until = now + 0.6
                elif right_ratio > PINCH_OFF:
                    right_pinched = False

                # Draw fingertip dots
                cv2.circle(frame, (fx, fy), 10, (0, 255, 255), cv2.FILLED)
                cv2.circle(frame, (tx, ty), 8, (255, 255, 0), cv2.FILLED)
                cv2.circle(frame, (midx, midy), 8, (255, 165, 0), cv2.FILLED)

                # Freeze cursor while approaching or holding a pinch
                is_pinching = left_pinched or right_pinched or left_ratio < PINCH_OFF or right_ratio < PINCH_OFF
                if not is_pinching:
                    # Map full webcam frame to laptop screen (5px edge margin for fail-safe)
                    target_x = map_value(fx, 0, frame_w, 5, screen_w - 5)
                    target_y = map_value(fy, 0, frame_h, 5, screen_h - 5)

                    # Smooth the cursor movement
                    curr_x = prev_x + (target_x - prev_x) / SMOOTHING
                    curr_y = prev_y + (target_y - prev_y) / SMOOTHING

                    pyautogui.moveTo(curr_x, curr_y)
                    prev_x, prev_y = curr_x, curr_y
                else:
                    # Highlight active pinch line
                    if left_pinched:
                        cv2.line(frame, (tx, ty), (fx, fy), (0, 255, 0), 3)
                    elif right_pinched:
                        cv2.line(frame, (tx, ty), (midx, midy), (0, 128, 255), 3)
    else:
        # Reset states when hand leaves the camera view
        sub_mode = "PAUSED"
        left_pinched = False
        right_pinched = False
        scroll_prev_y = None
        swipe_ref_x = None

    # Show current mode clearly on the small streamer cam window
    if sub_mode == "PAUSED":
        label = f"{app_mode} | PAUSED"
        mode_color = (0, 0, 255)
    elif app_mode == "MOUSE":
        label = f"MOUSE | {sub_mode}"
        mode_color = (0, 255, 0) if sub_mode == "MOVE" else (255, 255, 0)
    elif app_mode == "VOLUME":
        label = "VOLUME"
        mode_color = (255, 165, 0)
    else:
        label = "PRESENTATION"
        mode_color = (255, 100, 255)

    cv2.putText(frame, label, (15, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.5, mode_color, 4)
    cv2.putText(frame, "m:Mouse v:Vol p:PPT", (15, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    cv2.putText(frame, "q or Ctrl+Shift+Q: Quit", (15, 138), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (200, 200, 200), 2)

    # Show action feedback briefly (click / volume / slide)
    if now < click_text_until and sub_mode != "PAUSED":
        cv2.putText(frame, click_text, (15, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (0, 255, 0), 5)

    cv2.imshow("Air Mouse", frame)

    # Quit cleanly if X close button is clicked OR Ctrl+Shift+Q is pressed globally
    if cv2.getWindowProperty("Air Mouse", cv2.WND_PROP_VISIBLE) < 1 or is_global_quit_pressed():
        break

    # Keyboard shortcuts to switch modes or quit (when camera window is focused)
    key = cv2.waitKey(1) & 0xFF
    if key in (ord("q"), ord("Q")):
        break
    elif key in (ord("m"), ord("M")):
        app_mode = "MOUSE"
        left_pinched = False
        right_pinched = False
        scroll_prev_y = None
        swipe_ref_x = None
        click_text = ""
        prev_x, prev_y = pyautogui.position()
    elif key in (ord("v"), ord("V")):
        app_mode = "VOLUME"
        left_pinched = False
        right_pinched = False
        scroll_prev_y = None
        swipe_ref_x = None
        click_text = ""
        prev_x, prev_y = pyautogui.position()
    elif key in (ord("p"), ord("P")):
        app_mode = "PRESENTATION"
        left_pinched = False
        right_pinched = False
        scroll_prev_y = None
        swipe_ref_x = None
        click_text = ""
        prev_x, prev_y = pyautogui.position()

# Release resources and close window
cap.release()
hands.close()
cv2.destroyAllWindows()
