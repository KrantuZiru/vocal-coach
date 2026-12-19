# Vocal Coach

A Windows app that listens while you sing and shows how close you are to the note.

![The Live pitch tab](screenshot.png)

It also [runs in your browser](https://krantu.net/vocal-coach/), with nothing to download.

- **Live pitch**: the note you're on, how many cents sharp or flat, and whether it's steady, wobbling or vibrato.
- **Match a note**: hear a note and sing it back, with the tone on or from memory.
- **Exercises**: long tones, scales, arpeggios and jumps, with a score.
- **Sing along**: load a vocal track and it reads the melody for you to follow. Add a backing track, loop a phrase, and listen back to your take.
- **My range**: a keyboard that fills in as you sing, with a rough voice type and what to work on.

Nothing is sent anywhere. Settings and practice history are kept in `%APPDATA%\VocalCoach`.

## Download

Get **VocalCoach.exe** from the [latest release](https://github.com/KrantuZiru/vocal-coach/releases/latest) and run it. There's nothing to install.

The exe isn't code-signed, so Windows SmartScreen may warn about an unknown publisher. GitHub builds it from this source ([workflow](.github/workflows/release.yml)).

## Run from source

```
pip install -r requirements.txt
pythonw "Vocal Coach.pyw"
```

Needs 64-bit Windows and Python 3.14.

## Good to know

- **Use headphones** for tones and music, or the microphone hears them instead of you.
- If your line sits to the right of the target while you're singing in time, raise **Latency correction** in Settings.
- Sing along works best with just the singer's voice. A vocal remover such as UVR or Applio can split a song.
- Stop if singing hurts.

## License

The code is [MIT](LICENSE). The exe also contains Python, Qt (PySide6, LGPL), NumPy, PortAudio and libsndfile, which have their own licenses.
