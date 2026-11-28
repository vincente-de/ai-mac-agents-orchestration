
import os
import re
import time
import subprocess
import numpy as np
import speech_recognition as sr

from faster_whisper import WhisperModel


# Configuration
MIC_INDEX = int(os.getenv("VINCENTE_MIC_INDEX", "-1"))

MODEL_NAME = os.getenv(
    "VINCENTE_WHISPER_MODEL", "small.en"
)

recognizer = sr.Recognizer()

recognizer.energy_threshold = 200
recognizer.dynamic_energy_threshold = True
recognizer.pause_threshold = 1.0
recognizer.phrase_threshold = 0.2
recognizer.non_speaking_duration = 0.4

model = None


# Common wake-word transcription variations
WAKE_WORD = re.compile(
    r"^\s*hey[\s,.-]+"
    r"(vincente|vincent|vicente)"
    r"\b[\s,.:!?-]*",
    re.IGNORECASE
)


def microphone():

    if MIC_INDEX == -1:
        return sr.Microphone()

    return sr.Microphone(
        device_index=MIC_INDEX
    )


def initialize():

    global model

    print("Initializing Vincente voice system...")

    print("Available microphones:")

    for index, name in enumerate(
        sr.Microphone.list_microphone_names()
    ):
        print(f"{index}: {name}")

    print(f"Selected microphone: {MIC_INDEX}")
    print(f"Loading Whisper model: {MODEL_NAME}")

    model = WhisperModel(
        MODEL_NAME,
        device="cpu",
        compute_type="int8"
    )

    with microphone() as source:

        print("Calibrating microphone.")
        print("Please remain silent for 2 seconds.")

        recognizer.adjust_for_ambient_noise(
            source,
            duration=2
        )

    print(
        "Energy threshold:",
        recognizer.energy_threshold
    )

    print("Voice initialization completed.")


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

    time.sleep(0.5)


def listen(timeout=10, phrase_time_limit=15):

    with microphone() as source:

        print("Listening...")

        try:

            audio = recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_time_limit
            )

        except sr.WaitTimeoutError:

            print("No speech detected.")
            return ""

    print("Audio captured.")

    raw_audio = audio.get_raw_data(
        convert_rate=16000,
        convert_width=2
    )

    samples = (
        np.frombuffer(
            raw_audio,
            dtype=np.int16
        ).astype(np.float32) / 32768.0
    )

    if samples.size == 0:
        print("Empty audio.")
        return ""

    rms = np.sqrt(np.mean(samples ** 2))

    print(f"Audio level: {rms:.4f}")
    print("Recognizing speech...")

    try:

        segments, info = model.transcribe(
            samples,
            language="en",
            beam_size=3,
            vad_filter=False,
            condition_on_previous_text=False
        )

        text = " ".join(
            segment.text.strip()
            for segment in segments
        ).strip()

        print(f"Recognized speech: [{text}]")

        return text

    except Exception as exc:

        print(f"Speech recognition error: {exc}")

        return ""


def get_command():

    text = listen()

    if not text:
        return None

    match = WAKE_WORD.match(text)

    if not match:

        print(f"Wake word not detected: {text}")

        return None

    print("Wake word detected!")

    command = text[match.end():].strip()

    # Wake word followed by a command
    if command:

        print(f"Command: {command}")

        return command

    # Wake word spoken separately
    speak("Yes, how can I help you?")

    command = listen(
        timeout=10,
        phrase_time_limit=15
    )

    return command or None


if __name__ == "__main__":

    initialize()

    speak("Vincente is ready.")

    try:

        while True:

            command = get_command()

            if not command:
                continue

            if command.lower().strip(" .!?") in {
                "exit",
                "go offline",
                "shutdown vincente"
            }:

                speak("Goodbye.")
                break

            speak(f"You said {command}")

    except KeyboardInterrupt:

        print("\nVincente stopped.")
