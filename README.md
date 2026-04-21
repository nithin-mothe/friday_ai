# FRIDAY V1

FRIDAY is a Windows desktop voice assistant built with Python, Groq, speech recognition, local system actions, and text-to-speech.

## What FRIDAY can do

- Listen to spoken commands and questions
- Convert speech to text with Groq Whisper
- Understand intent with Groq structured JSON prompting
- Maintain short conversation context and follow-ups
- Open Chrome, VS Code, and File Explorer
- Search Google and open YouTube results
- Read basic system information
- Perform safe local file actions
- Speak responses aloud with Windows SAPI / pyttsx3 fallback

## Important deployment note

FRIDAY is a desktop assistant, not a web app.

Because it needs microphone access, local text-to-speech, and system actions on the user's own machine, the correct free launch path for V1 is:

1. Push the source code to GitHub
2. Publish a Windows build in GitHub Releases
3. Let testers download the release and add their own Groq API key in a local `.env`

A normal cloud deployment will not let FRIDAY open apps or control the system on the user's device.

## Run from source

1. Install Python 3.11+
2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env`
4. Add your Groq API key to `.env`
5. Start FRIDAY:

```powershell
python main.py
```

## Build a Windows executable

Use the included build script:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_release.ps1
```

This generates:

- `dist/FRIDAY.exe`
- `release/FRIDAY-v1-windows.zip`

## Release for testers

1. Upload the repository to GitHub
2. Create a GitHub Release
3. Attach `release/FRIDAY-v1-windows.zip`
4. Tell testers to:
   - extract the zip
   - copy `.env.example` to `.env`
   - add their own `GROQ_API_KEY`
   - run `FRIDAY.exe`

## Why the API key is not bundled

Do not publish a real Groq API key in a public repository or release bundle.

If you embed your personal key, anyone can use it, exhaust limits, or abuse it. For public testing, each tester should use their own free Groq key, or V2 should introduce a secured backend service.

## Project structure

```text
actions/
config/
core/
data/
integrations/
utils/
voice/
main.py
requirements.txt
```
