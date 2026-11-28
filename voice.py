
import re
import time
import subprocess
import numpy as np
import speech_recognition as sr

from faster_whisper import WhisperModel


recognizer = sr.Recognizer()
recognizer.pause_threshold = 0.8

model = None

WAKE_WORD = re.compile(
    r"^\s*hey[\s,]+vincente\b[\s,.:!?-]*",
    re.IGNORECASE
)


def initialize():
    global model

    print("Loading speech recognition model...")

    model = WhisperModel(
        "base.en",
        device="cpu",
        compute_type="int8"
    )

    with sr.Microphone() as source:
        print("Calibrating microphone...")
        recognizer.adjust_for_ambient_noise(
            source, duration=1
        )


def speak(text):
    text = str(text).strip()

    if not text:
        return

    print(f"VINCENTE: {text}")

    subprocess.run(
        ["/usr/bin/say"],
        input=text,
        text=True,
        timeout=60,
        check=True
    )

    # Reduce speaker echo before listening again
    time.sleep(0.4)


def listen(timeout=5, phrase_time_limit=10):

    with sr.Microphone() as source:

        try:
            audio = recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_time_limit
            )

        except sr.WaitTimeoutError:
            return ""

    raw_audio = audio.get_raw_data(
        convert_rate=16000,
        convert_width=2
    )

    samples = (
        np.frombuffer(raw_audio, dtype=np.int16)
        .astype(np.float32) / 32768.0
    )

    segments, _ = model.transcribe(
        samples,
        language="en",
        beam_size=1,
        vad_filter=True,
        condition_on_previous_text=False
    )

    return " ".join(
        segment.text.strip()
        for segment in segments
    ).strip()


def get_command():

    text = listen()

    if not text:
        return None

    match = WAKE_WORD.match(text)

    if not match:
        return None

    # Example: "Hey Vincente, open Safari"
    command = text[match.end():].strip()

    if command:
        return command

    # Example: "Hey Vincente"
    speak("Yes, how can I help you?")

    command = listen(
        timeout=8,
        phrase_time_limit=15
    )

    return command or None


if __name__ == "__main__":

    initialize()

    speak("Vincente is ready.")

    while True:

        command = get_command()

        if command:
            print("Command:", command)
            speak(f"You said {command}")
