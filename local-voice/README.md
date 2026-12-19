# OpenCode Omni for Apple Silicon

This preview targets the Rune desktop plugin API in OpenCode 2.6.4 (contract 1.22).
It adds a microphone and task dictation to the composer toolbar. The app supervises
one local Python worker. No separate terminal, local HTTP server or cloud speech API
is needed during a call. This plugin is independent of the legacy Electron code.

## Install

Use native arm64 Python 3.12. Run from the repository root:

```sh
python3.12 -I local-voice/setup.py
```

Setup installs Moshi MLX 0.3.0 and Vosk 0.3.44 in a private environment under
`~/.local/share/opencode-omni`. It checks SHA-256 hashes for the downloaded models.
Allow about 6 GB of space. The default is [Moshiko Q4](https://huggingface.co/kyutai/moshiko-mlx-q4).
Add `--both` for [Moshika Q4](https://huggingface.co/kyutai/moshika-mlx-q4) as well
(about another 4.8 GB). These models primarily speak English.
German dictation uses [Vosk small DE 0.15](https://alphacephei.com/vosk/models).
Review the respective model licenses before redistribution or commercial use.

Setup registers Omni in the stable macOS profile under
`~/Library/Application Support/rune-opencode.stable/plugins/opencode-omni`.
Quit OpenCode fully and reopen it from the Dock. Enable Omni if prompted.
For a runtime already installed at the default path, run `python3.12 -I local-voice/register.py`.
To uninstall the desktop extension, move that single plugin folder outside the plugins directory.

For development, install with `--manual` on a clean profile and load for one launch:

```sh
open -a OpenCode --args --plugin-dir "$HOME/.local/share/opencode-omni/plugin"
```

For a custom install, pass `--root /absolute/path` to setup and use that path
followed by `/plugin` for launch. The installed runtime.js contains absolute paths.
Do not load the source gui directory directly. Allow the plugin's process and
microphone capabilities when prompted. The Python audio worker uses the system
default input and output via PortAudio. Allow microphone access in macOS if asked.

## In an existing chat

| Control                       | Action                                                                                                    |
| ----------------------------- | --------------------------------------------------------------------------------------------------------- |
| Microphone or `/omni`         | Start or end a direct speech-to-speech call. Wait for **Omni live**. Use headphones.                      |
| Model name                    | Cycle installed voices before a call. Disabled with just one model.                                       |
| **Stumm** or `/omni-mute`     | Replace microphone frames with silence while keeping playback active. The device stays open.              |
| **Beenden**                   | Close the audio stream and unload the model. Calls end after five minutes.                                |
| **Diktat DE** or `/omni-task` | Dictate a German task in a separate mode for up to 60 seconds. Wait for **Diktat DE** in the status area. |
| **Einfügen**                  | Insert the recognized text at the active cursor. Review before sending.                                   |

In dictation mode, say “Diktat beenden” or “Diktat abbrechen” as a separate
utterance with a pause on each side. Recognition is imperfect. Use the button
if needed. Switching sessions cancels the worker. Narrow toolbars may hide the
model and dictation buttons. Slash commands remain available.

The voice model does not read code, messages or the screen and cannot run tools.
Only German dictation writes into the composer. Sending that draft uses your normal
OpenCode provider and its data policy. Audio stays in memory. The worker keeps
no recordings. The old GPT-Live plugin is not required.

## Verification

Run the following from the repository root after setup:

```sh
node --test local-voice/checks/host.cjs
"$HOME/.local/share/opencode-omni/mlx/bin/python" -IB local-voice/checks/audio.py
```

Set OMNI_ROOT to your custom install directory if applicable. The tests use a
simulated Rune host and a real Mimi codec round trip. They do not prove live
MLX performance, host permissions or real microphone operation. For a live check,
start offline, speak, mute, resume and end. Verify the microphone indicator goes
away. Check that switching sessions while dictating does not insert a draft.
