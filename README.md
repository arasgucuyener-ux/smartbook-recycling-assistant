# SmartBook Recycling Assistant

A Raspberry Pi recycling-bin demo that captures a waste item, classifies it with Gemini, opens the matching servo-controlled compartment, reads feedback aloud in Turkish, and starts a camera-assisted jumping game.

## Security

The API key included in the original pasted snippet has been intentionally removed. Because it was shared in chat, revoke/rotate that key in Google AI Studio before using this project. Set the replacement key only in the environment; never commit it:

```bash
export GEMINI_API_KEY='your-new-key'
```

## Hardware

- Raspberry Pi with a supported camera and `Picamera2`
- GPIO-connected button on BCM 17
- Servos on BCM 27 (PLASTIK), 23 (METAL), 24 (KAGIT), and 22 (DIGER)
- External power for servos is recommended; connect grounds together
- Display and audio output for the interface and speech

Check your board's GPIO and power requirements before connecting hardware. Servo pin assignments are in `smartbook.py`.

## Install and run

Install Raspberry Pi OS packages for `python3-picamera2`, `python3-lgpio`, `mpg123`, and the audio stack. Then install the Python packages in `requirements.txt` in an environment that can access the system Picamera2 packages. Configure `GEMINI_API_KEY` and run:

```bash
python3 smartbook.py
```

Press the button after showing an item to the camera. Press Escape during the mini-game to end it. The game also detects jumps from movement in the camera view. Scores are saved to `~/smartbook-scores.json`.

The program uses Gemini's `gemini-2.5-flash` model. Review the classification and educational text for your classroom before deployment; AI results may be incorrect. This is a hardware demo, not a safety-certified waste-handling system.
