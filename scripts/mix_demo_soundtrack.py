"""Speed up demo recording and mix in Lyria lo-fi soundtrack."""

import base64
import json
import os
import re
import subprocess
import httpx

PROJECT = "project-869223d4-d271-4096-be9"
REGION = "us-central1"
FFMPEG = "/Users/ay/Library/Caches/ms-playwright/ffmpeg-1013/ffmpeg-mac"
VIDEO_INPUT = "/Users/ay/build-with-gemini/pulse-gta/pulse_gta_demo.webm"
TEMP_SPED = "/tmp/pulse_gta_sped.webm"
MUSIC_WAV = "/tmp/pulse_gta_music.wav"
FINAL_OUTPUT = "/Users/ay/build-with-gemini/pulse-gta/pulse_gta_demo.webm"


def get_token():
    out = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True)
    return out.strip()


def generate_music():
    print("1. Generating background music with Lyria (lyria-002)...")
    token = get_token()
    url = f"https://{REGION}-aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/{REGION}/publishers/google/models/lyria-002:predict"
    payload = {
        "instances": [
            {
                "prompt": "upbeat chill lofi hip hop beat, mellow electric piano, warm bass, vinyl crackle, relaxing tempo"
            }
        ],
        "parameters": {"sample_count": 1},
    }
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    with httpx.Client(timeout=60) as client:
        res = client.post(url, json=payload, headers=headers)
        res.raise_for_status()
        data = res.json()
        b64 = data["predictions"][0]["bytesBase64Encoded"]
        wav_bytes = base64.b64decode(b64)
        with open(MUSIC_WAV, "wb") as f:
            f.write(wav_bytes)
    print(f"Music saved to {MUSIC_WAV} ({len(wav_bytes)} bytes)")


def speed_up_video():
    print("2. Speeding up video 2x to make it short and snappy...")
    # Use setpts=0.5*PTS to double playback speed
    cmd = [
        FFMPEG,
        "-y",
        "-i",
        VIDEO_INPUT,
        "-filter:v",
        "setpts=0.5*PTS",
        "-an",
        TEMP_SPED,
    ]
    subprocess.check_call(cmd)
    print(f"Sped-up video saved to {TEMP_SPED}")


def get_duration(file_path):
    proc = subprocess.Popen([FFMPEG, "-i", file_path], stderr=subprocess.PIPE, text=True)
    _, err = proc.communicate()
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return None


def mix_music():
    print("3. Mixing soundtrack into video with fades...")
    dur = get_duration(TEMP_SPED)
    print(f"Final video duration: {dur:.2f} seconds")

    fade_in = min(1.0, dur / 4)
    fade_out_dur = min(2.5, dur / 3)
    fade_out_start = max(0.0, dur - fade_out_dur)
    volume = 0.65

    af = f"afade=t=in:st=0:d={fade_in:.2f},afade=t=out:st={fade_out_start:.2f}:d={fade_out_dur:.2f},volume={volume}"

    temp_final = "/tmp/pulse_gta_final.webm"
    cmd = [
        FFMPEG,
        "-y",
        "-i",
        TEMP_SPED,
        "-stream_loop",
        "-1",
        "-i",
        MUSIC_WAV,
        "-filter:a",
        af,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "copy",
        "-c:a",
        "libopus",
        "-b:a",
        "128k",
        "-shortest",
        temp_final,
    ]
    subprocess.check_call(cmd)
    os.replace(temp_final, FINAL_OUTPUT)
    print(f"✅ Success! Scored, snappy demo video saved to: {FINAL_OUTPUT}")


if __name__ == "__main__":
    generate_music()
    speed_up_video()
    mix_music()
