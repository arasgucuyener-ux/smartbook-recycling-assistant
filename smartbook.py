"""SmartBook: Raspberry Pi recycling assistant with Gemini, servos and a mini-game."""

import asyncio
import json
import os
import time
from datetime import date
from pathlib import Path

import edge_tts
import pygame
from gpiozero import AngularServo, Button
from gpiozero.pins.lgpio import LGPIOFactory
from google import genai
from google.genai import types
from picamera2 import Picamera2
from pydantic import BaseModel, Field

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise RuntimeError("Set the GEMINI_API_KEY environment variable before starting.")

VOICE = "tr-TR-EmelNeural"
SCORE_FILE = Path.home() / "smartbook-scores.json"
BUTTON_PIN = 17
SERVO_PINS = {"PLASTIK": 27, "METAL": 23, "KAGIT": 24, "DIGER": 22}
VALID_CATEGORIES = set(SERVO_PINS)

class WasteResult(BaseModel):
    kategori: str = Field(description="PLASTIK, METAL, KAGIT, or DIGER")
    tam_sesli_mesaj: str = Field(description="Short, friendly Turkish spoken feedback")

PROMPT = """Classify the object in this image as exactly one of PLASTIK, METAL, KAGIT, DIGER.
PLASTIK: plastic bottles, packaging, bags. METAL: cans, foil. KAGIT: paper, cardboard.
DIGER: glass, food, electronics, or anything else. Respond in Turkish with JSON fields
kategori and tam_sesli_mesaj. Include a short object description, where it goes, one
useful environmental fact, and an encouraging thank-you. Do not invent certainty."""

client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=15000))


def load_scores():
    today = date.today().isoformat()
    try:
        data = json.loads(SCORE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Score file could not be read: {exc}")
        data = {}
    return {
        "date": today,
        "daily": int(data.get("daily", 0)) if data.get("date") == today else 0,
        "all_time": int(data.get("all_time", 0)),
    }


def save_score(score):
    data = load_scores()
    data["daily"] = max(score, data["daily"])
    data["all_time"] = max(score, data["all_time"])
    SCORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SCORE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(SCORE_FILE)
    return data


def classify(image_path):
    image = Path(image_path).read_bytes()
    if not image:
        raise ValueError("The camera returned an empty image.")
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[types.Part.from_bytes(data=image, mime_type="image/jpeg"), PROMPT],
        config=types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=WasteResult,
            temperature=0.4,
        ),
    )
    result = WasteResult.model_validate_json(response.text)
    result.kategori = result.kategori.strip().upper()
    if result.kategori not in VALID_CATEGORIES:
        result.kategori = "DIGER"
    if not result.tam_sesli_mesaj.strip():
        raise ValueError("Gemini returned an empty spoken message.")
    return result.kategori, result.tam_sesli_mesaj.strip()


async def speak_async(text, filename):
    await edge_tts.Communicate(text, VOICE).save(filename)


def speak(text, filename="response.mp3"):
    asyncio.run(speak_async(text, filename))
    os.system(f"mpg123 -q {filename}")


def run_game(screen, font, camera):
    width, height = screen.get_size()
    ground = height - 90
    player = pygame.Rect(90, ground - 54, 42, 54)
    obstacles = []
    velocity = 0
    score = 0
    clock = pygame.time.Clock()
    previous_frame = None
    last_jump = 0.0
    alive = True
    while alive:
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                alive = False
            if event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE and player.bottom >= ground:
                velocity = -21

        try:
            frame = camera.capture_array("main")
            small = pygame.surfarray.make_surface(frame[::12, ::12, :3].swapaxes(0, 1))
            pixels = pygame.surfarray.array3d(small).mean(axis=2)
            if previous_frame is not None and abs(pixels - previous_frame).mean() > 22 and time.monotonic() - last_jump > 0.4 and player.bottom >= ground:
                velocity = -21
                last_jump = time.monotonic()
            previous_frame = pixels
        except Exception as exc:
            print(f"Jump sensor unavailable: {exc}")

        velocity += 1.2
        player.y += int(velocity)
        if player.bottom >= ground:
            player.bottom = ground
            velocity = 0

        if not obstacles or obstacles[-1].x < width - 260:
            obstacles.append(pygame.Rect(width, ground - 38, 24, 38))
        for obstacle in obstacles[:]:
            obstacle.x -= 9
            if obstacle.right < 0:
                obstacles.remove(obstacle)
                score += 10
            if player.colliderect(obstacle):
                alive = False

        screen.fill((224, 242, 254))
        pygame.draw.line(screen, (46, 125, 50), (0, ground), (width, ground), 5)
        pygame.draw.rect(screen, (46, 125, 50), player, border_radius=8)
        for obstacle in obstacles:
            pygame.draw.rect(screen, (30, 130, 76), obstacle, border_radius=5)
        screen.blit(font.render(f"PUAN: {score}", True, (20, 35, 45)), (width - 210, 24))
        pygame.display.flip()
        clock.tick(30)

    saved = save_score(score)
    screen.fill((25, 35, 45))
    message = font.render(f"Oyun bitti: {score}  |  Rekor: {saved['all_time']}", True, (255, 255, 255))
    screen.blit(message, message.get_rect(center=(width // 2, height // 2)))
    pygame.display.flip()
    time.sleep(3)


def main():
    factory = LGPIOFactory()
    button = Button(BUTTON_PIN, pull_up=True, bounce_time=0.2, pin_factory=factory)
    servos = {
        category: AngularServo(pin, min_angle=0, max_angle=180,
                               min_pulse_width=0.0005, max_pulse_width=0.0025,
                               pin_factory=factory)
        for category, pin in SERVO_PINS.items()
    }
    camera = Picamera2()
    camera.configure(camera.create_still_configuration(main={"size": (640, 480), "format": "RGB888"}))
    pygame.init()
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    font = pygame.font.SysFont("dejavusans", 34, bold=True)
    try:
        camera.start()
        time.sleep(2)
        while True:
            screen.fill((20, 45, 70))
            screen.blit(font.render("Atığı gösterip düğmeye bas", True, "white"), (40, 40))
            pygame.display.flip()
            while not button.is_pressed:
                pygame.event.pump()
                time.sleep(0.05)

            camera.capture_file("waste.jpg")
            try:
                category, message = classify("waste.jpg")
            except Exception as exc:
                print(f"Waste analysis failed; routing safely to DIGER: {exc}")
                category, message = "DIGER", "Analiz yapılamadı. Atığınız diğer bölümüne yönlendirildi."

            screen.fill((34, 100, 70))
            screen.blit(font.render(f"Bölüm: {category}", True, "white"), (40, 40))
            pygame.display.flip()
            try:
                speak(message)
            except Exception as exc:
                print(f"Speech playback failed: {exc}")

            servo = servos[category]
            servo.angle = 90
            time.sleep(3)
            servo.angle = 0
            time.sleep(0.4)
            servo.detach()
            run_game(screen, font, camera)
    except KeyboardInterrupt:
        print("Shutting down.")
    finally:
        camera.stop()
        for servo in servos.values():
            servo.detach()
        button.close()
        camera.close()
        pygame.quit()
        factory.close()


if __name__ == "__main__":
    main()
