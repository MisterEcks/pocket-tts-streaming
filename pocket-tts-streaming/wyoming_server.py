import threading
import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import wave
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from functools import partial

# Has to be set before huggingface_hub is imported, otherwise the models are stored
# inside the container and downloaded again whenever it is recreated
DATA_DIR = Path(os.getenv("DATA_DIR", "/share/pocket_tts_streaming"))
os.environ["HF_HOME"] = str(DATA_DIR / "models")

import torch
from aiohttp import ClientSession, ClientTimeout, UnixConnector, web
from huggingface_hub import try_to_load_from_cache
from pocket_tts import TTSModel, export_model_state
from pocket_tts.utils.utils import get_predefined_voice
from stream2sentence import generate_sentences
from watchdog.events import FileSystemEventHandler
from watchdog.observers.polling import PollingObserver as Observer
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.info import Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.tts import (Synthesize, SynthesizeStart, SynthesizeStop, 
                         SynthesizeChunk)
from wyoming.event import Event

import markdown_cleanup
import workaround_german_numbers as german_numbers
from web_ui import create_app

# Optimize for inference
torch.set_grad_enabled(False)

# Voice states in the root of the voices folder belong to this model
DEFAULT_LANGUAGE = "english_2026-01"

LANGUAGE_CODES = {
    "english": "en", "german": "de", "french": "fr", "spanish": "es",
    "italian": "it", "portuguese": "pt", "dutch": "nl"
}

# Predefined voices of pocket-tts, available for every language model
BUILTIN_VOICES = [
    "alba", "anna", "azelma", "bill_boerst", "caro_davy", "charles", "cosette",
    "daan", "eponine", "estelle", "eve", "fantine", "george", "giovanni",
    "jane", "javert", "jean", "juergen", "lola", "marius", "mary",
    "michael", "paul", "peter_yearsley", "rafael", "stuart_bell", "vera"
]

def load_config():
    base_data = DATA_DIR
    opts_path = Path("/data/options.json")
    
    config = {
        "hf_token": os.getenv("HF_TOKEN", ""),
        "port": int(os.getenv("WYOMING_PORT", 10222)),
        "language": os.getenv("POCKET_TTS_LANGUAGE", DEFAULT_LANGUAGE),
        "voice": os.getenv("DEFAULT_VOICE", "alba"),
        "log_level": os.getenv("LOG_LEVEL", "info").upper(),
        "data_dir": base_data,
        "models_dir": base_data / "models",
        "voices_dir": base_data / "voices",
        "media_dir": Path(os.getenv("MEDIA_DIR", "/media")),
        "custom_voices": {},
        "web_port": int(os.getenv("WEB_PORT", 8099)),
        "s2s_quick_yield": True,
        "s2s_min_sentence_len": 15,
        "s2s_min_first_frag": 10,
        "s2s_force_first_frag_words": 20,
        "enable_phonetic_dict": True,
        "dict_path": base_data / "pronunciations.json",
        "pytorch_threads": 4,
        "speaker_tail_padding": 0.3,
        "volume_gain": float(os.getenv("VOLUME_GAIN", 1.5))
    }
    
    if opts_path.exists():
        try:
            opts = json.loads(opts_path.read_text())
            for k in ["hf_token", "port", "language", "voice", "log_level"]:
                if k in opts: config[k] = opts[k]
            if (opts.get("custom_voice") or "").strip():
                config["voice"] = opts["custom_voice"].strip()
            config["custom_voices"] = {v["name"]: v["file"].strip() for v in opts.get("custom_voices") or []}
            
            if "s2s_quick_yield_single_sentence_fragment" in opts: 
                config["s2s_quick_yield"] = bool(opts["s2s_quick_yield_single_sentence_fragment"])
            if "s2s_minimum_sentence_length" in opts: 
                config["s2s_min_sentence_len"] = int(opts["s2s_minimum_sentence_length"])
            if "s2s_minimum_first_fragment_length" in opts: 
                config["s2s_min_first_frag"] = int(opts["s2s_minimum_first_fragment_length"])
            if "s2s_force_first_fragment_after_words" in opts:
                config["s2s_force_first_frag_words"] = int(opts["s2s_force_first_fragment_after_words"])
            if "enable_phonetic_dict" in opts:
                config["enable_phonetic_dict"] = bool(opts["enable_phonetic_dict"])
            if "pytorch_threads" in opts:
                config["pytorch_threads"] = int(opts["pytorch_threads"])
            if "speaker_tail_padding" in opts:
                config["speaker_tail_padding"] = float(opts["speaker_tail_padding"])
            if "volume_gain" in opts:
                config["volume_gain"] = float(opts["volume_gain"])
                
        except Exception as e:
            print(f"CRITICAL: Failed to parse options.json: {e}")

    # Voice states only work with the model that exported them, so keep them apart per language
    config["language_code"] = LANGUAGE_CODES.get(config["language"].split("_")[0], "en")
    config["states_dir"] = config["voices_dir"]
    if config["language"] != DEFAULT_LANGUAGE:
        config["states_dir"] = config["voices_dir"] / config["language"]
    # States of the custom_voices option, managed by the add-on alone
    config["configured_dir"] = base_data / "configured_voices" / config["language"]
            
    return config

CFG = load_config()

# Configure Logging
LOG_LEVEL = getattr(logging, CFG["log_level"].upper(), logging.INFO)
logging.basicConfig(level=LOG_LEVEL, format='%(levelname)s:%(name)s: %(message)s')
_LOGGER = logging.getLogger("PocketTTSStreaming")
_LOGGER.setLevel(LOG_LEVEL)

# Environment Setup
if CFG["hf_token"]: 
    os.environ["HF_TOKEN"] = CFG["hf_token"]

CFG["voices_dir"].mkdir(parents=True, exist_ok=True)
CFG["states_dir"].mkdir(parents=True, exist_ok=True)
CFG["configured_dir"].mkdir(parents=True, exist_ok=True)
CFG["models_dir"].mkdir(parents=True, exist_ok=True)

# Apply the configured PyTorch threads (Ideal for your CPU-only setup)
torch.set_num_threads(CFG["pytorch_threads"])
_LOGGER.debug(f"PyTorch threads set to: {CFG['pytorch_threads']}")
_LOGGER.debug(f"Volume gain set to: {CFG['volume_gain']}x")

# Load Pronunciation Dictionary
PRONUNCIATION_DICT = {}
if CFG["enable_phonetic_dict"]:
    if CFG["dict_path"].exists():
        try:
            PRONUNCIATION_DICT = json.loads(CFG["dict_path"].read_text())
            _LOGGER.info(f"Loaded {len(PRONUNCIATION_DICT)} phonetic overrides.")
        except Exception as e:
            _LOGGER.error(f"Failed to load pronunciations.json: {e}")
    else:
        default_dict = {
            "HA": "Home Assistant",
            "HAOS": "Home Assistant O S",
            "Siobhan": "Shiv-awn"
        }
        try:
            CFG["dict_path"].write_text(json.dumps(default_dict, indent=4))
        except Exception as e:
            _LOGGER.error(f"Could not create default pronunciations.json: {e}")

def normalize_wav(wav_path):
    """Safely normalizes a 16-bit PCM wav file to 95% peak volume."""
    try:
        with wave.open(str(wav_path), 'rb') as wav:
            params = wav.getparams()
            frames = wav.readframes(params.nframes)
            
        if params.sampwidth != 2:
            _LOGGER.warning(f"Skipping normalization for {wav_path.name}: not 16-bit PCM.")
            return

        audio = np.frombuffer(frames, dtype=np.int16)
        peak = np.max(np.abs(audio))
        if peak == 0: return 
        
        multiplier = 31128.0 / peak
        if 0.95 < multiplier < 1.05:
            _LOGGER.debug(f"{wav_path.name} is already leveled. Skipping.")
            return
            
        audio_norm = np.clip(audio * multiplier, -32768, 32767).astype(np.int16)
        with wave.open(str(wav_path), 'wb') as wav:
            wav.setparams(params)
            wav.writeframes(audio_norm.tobytes())
            
        _LOGGER.info(f"Normalized {wav_path.name} (Volume scaled by {multiplier:.2f}x)")
    except Exception as e:
        _LOGGER.error(f"Failed to normalize {wav_path.name}: {e}")

def clone_voice(model, wav_path):
    """Clones a wav file into a voice state for the loaded language model."""
    normalize_wav(wav_path)
    state = model.get_state_for_audio_prompt(str(wav_path))
    export_model_state(state, str(CFG["states_dir"] / f"{wav_path.stem}.safetensors"))
    wav_path.rename(wav_path.with_suffix(".wav.done"))

def find_source(file_name):
    """Finds the audio file of a custom_voices entry. Paths outside of the two folders are refused."""
    for root in (CFG["voices_dir"], CFG["media_dir"]):
        # A file cloned from the folder earlier carries the suffix .done
        for candidate in (root / file_name, root / f"{file_name}.done"):
            if candidate.is_file() and candidate.resolve().is_relative_to(root.resolve()):
                return candidate
    raise FileNotFoundError(f"'{file_name}' not found in {CFG['voices_dir']} or {CFG['media_dir']}")

def is_configured_source(path):
    """Files used by custom_voices are left alone by the automatic folder cloning."""
    return path in {CFG["voices_dir"] / f for f in CFG["custom_voices"].values()}

def convert_audio_file(source, wav_path):
    """Converts any audio file to a leveled 16-bit wav of at most 30 seconds."""
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-vn", "-t", "30",
         "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(wav_path)],
        capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        _LOGGER.debug(f"ffmpeg: {result.stderr.strip()}")
        raise ValueError("The file could not be read as audio.")
    normalize_wav(wav_path)

class VoiceStates:
    """All voices by name. Built-in voices are downloaded and loaded on first use."""

    def __init__(self):
        self.model = None
        self._states = {}
        self._lock = threading.Lock()

    def __contains__(self, name): return name in self._states or name in BUILTIN_VOICES
    def __iter__(self): return iter(sorted({*list(self._states), *BUILTIN_VOICES}))
    def __setitem__(self, name, state): self._states[name] = state
    def __delitem__(self, name): del self._states[name]

    def own(self):
        return [name for name in sorted(list(self._states)) if name not in BUILTIN_VOICES]

    def load(self, name):
        """Returns the state of a voice. Blocks while downloading, so call it from a worker thread."""
        if name not in self._states:
            if name not in BUILTIN_VOICES: raise ValueError(f"Unknown voice: {name}")
            with self._lock:
                if name not in self._states:
                    _LOGGER.info(f"Loading built-in voice {name}...")
                    self._states[name] = self.model.get_state_for_audio_prompt(name)
        return self._states[name]

    def is_downloaded(self, name):
        if name in self._states: return True
        path, revision = get_predefined_voice(CFG["language"], name).removeprefix("hf://").split("@")
        owner, repo, filename = path.split("/", 2)
        return isinstance(try_to_load_from_cache(f"{owner}/{repo}", filename, revision=revision), str)

def downloaded_bytes():
    """Disk space used by the downloaded models, including unfinished downloads."""
    total = 0
    for folder, _, files in os.walk(CFG["models_dir"]):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError: pass
    return total

class VoiceManager:
    """Custom voices from the configuration and the web page."""

    def __init__(self, voice_states):
        self.voice_states = voice_states
        self.phase = "Starting"  # What is being loaded, None when ready
        self._bytes_at_start = downloaded_bytes()

    @property
    def model(self): return self.voice_states.model

    def load_configured(self):
        """Loads the custom_voices option and clones new or changed files."""
        for path in CFG["configured_dir"].parent.glob("*/*"):
            if path.is_file() and path.stem not in CFG["custom_voices"]: path.unlink()

        for name, file_name in CFG["custom_voices"].items():
            state_path = CFG["configured_dir"] / f"{name}.safetensors"
            hash_path = state_path.with_suffix(".sha256")
            try:
                source = find_source(file_name)
                digest = hashlib.sha256(source.read_bytes()).hexdigest()
                if not (state_path.exists() and hash_path.exists() and hash_path.read_text() == digest):
                    if not self.model.has_voice_cloning:
                        raise RuntimeError("voice cloning needs hf_token and the accepted terms at "
                                           "https://huggingface.co/kyutai/pocket-tts")
                    _LOGGER.info(f"Cloning voice {name} from {source}...")
                    with tempfile.TemporaryDirectory() as tmp:
                        wav_path = Path(tmp) / "voice.wav"
                        convert_audio_file(source, wav_path)
                        state = self.model.get_state_for_audio_prompt(str(wav_path))
                    hash_path.unlink(missing_ok=True)
                    export_model_state(state, str(state_path))
                    hash_path.write_text(digest)
                self.voice_states[name] = self.model.get_state_for_audio_prompt(str(state_path))
            except Exception as e:
                _LOGGER.error(f"Custom voice {name} is not available: {e}")

    def _voice_type(self, name):
        if name in CFG["custom_voices"]: return "config"
        if (CFG["states_dir"] / f"{name}.safetensors").exists(): return "own"
        return "builtin" if name in BUILTIN_VOICES else "own"

    def describe(self):
        if self.phase:
            return {"ready": False, "language": CFG["language"], "phase": self.phase,
                    "downloaded_mb": max(0, downloaded_bytes() - self._bytes_at_start) // 1_000_000}
        voices = []
        for name in self.voice_states:
            kind, default = self._voice_type(name), name == CFG["voice"]
            voices.append({"name": name, "type": kind, "default": default,
                           "deletable": kind == "own" and not default,
                           "downloaded": self.voice_states.is_downloaded(name)})
        return {"ready": True, "language": CFG["language"], "language_code": CFG["language_code"],
                "cloning": self.model.has_voice_cloning, "voices": voices}

    def _check_ready(self):
        if self.phase: raise ValueError(f"Not ready yet: {self.phase}.")

    def speak(self, name, text):
        self._check_ready()
        state = self.voice_states.load(name)
        text = german_numbers.apply(markdown_cleanup.strip(text), CFG["language_code"])
        return b"".join(to_pcm(c) for c in self.model.generate_audio_stream(state, text))

    def add_uploaded(self, name, source):
        self._check_ready()
        if not self.model.has_voice_cloning:
            raise ValueError("Voice cloning is not available, check hf_token.")
        if name in self.voice_states or name in CFG["custom_voices"] or name in BUILTIN_VOICES:
            raise ValueError(f"The name {name} is already in use.")
        wav_path = source.with_name(f"{name}.wav")
        convert_audio_file(source, wav_path)
        state = self.model.get_state_for_audio_prompt(str(wav_path))
        self.voice_states[name] = state
        export_model_state(state, str(CFG["states_dir"] / f"{name}.safetensors"))
        # Kept like a file from the folder, to clone it again after a language change
        shutil.copyfile(wav_path, CFG["voices_dir"] / f"{name}.wav.done")
        _LOGGER.info(f"Added voice {name} from the web page")

    def delete(self, name):
        self._check_ready()
        if name not in self.voice_states: raise ValueError(f"Unknown voice: {name}")
        if self._voice_type(name) != "own": raise ValueError("Only your own uploaded voices can be deleted.")
        if name == CFG["voice"]: raise ValueError("The default voice cannot be deleted.")
        root = CFG["voices_dir"]
        folders = [root, *(p for p in root.iterdir() if p.is_dir())]
        for path in [root / f"{name}.wav.done", *(f / f"{name}.safetensors" for f in folders)]:
            path.unlink(missing_ok=True)
        del self.voice_states[name]
        _LOGGER.info(f"Deleted voice {name}")

def to_pcm(chunk):
    """Applies the volume gain and converts model output to 16-bit PCM."""
    gain = CFG["volume_gain"]
    if gain != 1.0:
        # Soft-clip peaks smoothly to [-1.0, 1.0] to boost loudness without harsh clipping
        chunk = torch.tanh(chunk * gain)
    else:
        chunk = chunk.clamp(-1.0, 1.0)
    return (chunk * 32767).to(torch.int16).cpu().numpy().tobytes()

def requeue_cloned_wavs():
    """Queues already cloned wavs again if they have no state for the current language."""
    if CFG["states_dir"] == CFG["voices_dir"]: return
    for done_path in CFG["voices_dir"].glob("*.wav.done"):
        wav_path = done_path.with_suffix("")
        if is_configured_source(wav_path): continue
        if not (CFG["states_dir"] / f"{wav_path.stem}.safetensors").exists() and not wav_path.exists():
            done_path.rename(wav_path)

class VoiceFolderHandler(FileSystemEventHandler):
    def __init__(self, model, voice_states, loop):
        self.model, self.voice_states, self.loop = model, voice_states, loop

    def _check_path(self, path_str):
        path = Path(path_str)
        if is_configured_source(path): return
        if path.suffix == ".wav" and path.parent == CFG["voices_dir"]:
            _LOGGER.info(f"New voice source detected: {path.name}")
            asyncio.run_coroutine_threadsafe(self._handle_new_wav(path), self.loop)
        elif path.suffix == ".safetensors" and path.parent == CFG["states_dir"]:
            _LOGGER.info(f"New voice state detected: {path.name}")
            asyncio.run_coroutine_threadsafe(self._handle_new_state(path), self.loop)

    def on_created(self, event):
        if not event.is_directory: self._check_path(event.src_path)
            
    def on_moved(self, event):
        if not event.is_directory: self._check_path(event.dest_path)

    async def _wait_for_stable_file(self, path, timeout=10):
        last_size = -1
        for _ in range(timeout * 2):
            try:
                if not path.exists(): return False
                current_size = path.stat().st_size
                if current_size == last_size and current_size > 0: return True
                last_size = current_size
            except Exception: pass
            await asyncio.sleep(0.5)
        return False

    async def _handle_new_wav(self, path):
        if await self._wait_for_stable_file(path):
            self.loop.run_in_executor(None, self._process_wav, path)

    async def _handle_new_state(self, path):
        if await self._wait_for_stable_file(path):
            self.loop.run_in_executor(None, self._load_voice, path)

    def _process_wav(self, path):
        try:
            _LOGGER.info(f"Cloning voice: {path.stem}...")
            start_time = time.time()
            clone_voice(self.model, path)
            _LOGGER.info(f"Successfully cloned {path.stem} in {time.time()-start_time:.2f}s")
        except Exception as e:
            _LOGGER.error(f"Failed to clone {path.name}: {e}", exc_info=(LOG_LEVEL == logging.DEBUG))

    def _load_voice(self, path):
        if path.stem not in self.voice_states:
            try:
                _LOGGER.info(f"Loading custom voice state: {path.stem}")
                self.voice_states[path.stem] = self.model.get_state_for_audio_prompt(str(path))
            except Exception as e:
                _LOGGER.error(f"Failed to load {path.name}: {e}")

class PocketTTSHandler(AsyncEventHandler):
    def __init__(self, model, voice_states, executor, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.model, self.voice_states, self.executor = model, voice_states, executor
        self.text_queue = asyncio.Queue()
        self.is_streaming = False

    async def run(self) -> None:
        try:
            await super().run()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, asyncio.IncompleteReadError):
            _LOGGER.debug("Client disconnected normally after receiving audio.")
        except Exception as e:
            _LOGGER.error(f"Unexpected connection error: {e}", exc_info=True)
  
    async def handle_event(self, event) -> bool:
        if event.type == "describe":
            await self.write_event(self._get_info().event())
            return True
        
        if SynthesizeStart.is_type(event.type):
            synth = SynthesizeStart.from_event(event)
            self.is_streaming = True
            asyncio.create_task(self.start_synthesis(synth.voice))
            return True

        if Synthesize.is_type(event.type):
            if self.is_streaming: return True
            synth = Synthesize.from_event(event)
            asyncio.create_task(self.start_synthesis(synth.voice, synth.text))
            return True
            
        if SynthesizeChunk.is_type(event.type):
            synth = SynthesizeChunk.from_event(event)
            await self.text_queue.put(synth.text)
            return True
            
        if SynthesizeStop.is_type(event.type):
            await self.text_queue.put(None)
            return True

        return True

    async def start_synthesis(self, voice_data, initial_text=None):
        voice_name = getattr(voice_data, "name", CFG["voice"]) if voice_data else CFG["voice"]
        
        await self.write_event(AudioStart(rate=24000, width=2, channels=1).event())
        
        if initial_text:
            await self.text_queue.put(initial_text)
            await self.text_queue.put(None)

        audio_queue = asyncio.Queue(maxsize=15)
        loop = asyncio.get_running_loop()
        abort_event = threading.Event()
        
        def text_iterator():
            while True:
                future = asyncio.run_coroutine_threadsafe(self.text_queue.get(), loop)
                val = future.result()
                if val is None or abort_event.is_set(): break
                yield val

        loop.run_in_executor(self.executor, self._run_generator, text_iterator, voice_name, audio_queue, loop, abort_event)
        
        try:
            while True:
                chunk = await audio_queue.get()
                if chunk is None: break
                await self.write_event(AudioChunk(audio=chunk, rate=24000, width=2, channels=1).event())
                await self.writer.drain()
        except (ConnectionResetError, BrokenPipeError):
            abort_event.set()
            await self.text_queue.put(None)
            return
        except Exception as e:
            _LOGGER.error(f"Stream Error: {e}", exc_info=True)
            abort_event.set()
            await self.text_queue.put(None)
        finally:
            abort_event.set()
            try:
                if not self.writer.is_closing():
                    if CFG["speaker_tail_padding"] > 0:
                        padding_bytes = int(24000 * 2 * CFG["speaker_tail_padding"])
                        if padding_bytes % 2 != 0: padding_bytes += 1
                        silence = bytes(padding_bytes)
                        await self.write_event(AudioChunk(audio=silence, rate=24000, width=2, channels=1).event())
                        _LOGGER.debug(f"Added {CFG['speaker_tail_padding']}s of silence padding.")
                    
                    await self.write_event(AudioStop().event())
                if not self.writer.is_closing():
                    await self.write_event(Event(type="synthesize-stopped", data={}))
                    await self.write_event(SynthesizeStop().event())
                    await self.writer.drain()
                    self.writer.close()
            except Exception:
                pass

    def _get_info(self):
        voices = [TtsVoice(name=n, languages=[CFG["language_code"]], installed=True, version="1.0",
                           attribution={"name": "Kyutai", "url": "https://kyutai.org"},
                           description=f"Pocket TTS: {n}") for n in self.voice_states]
        return Info(tts=[TtsProgram(name="Pocket TTS Streaming", installed=True, voices=voices, 
                                    version="1.3.3", supports_synthesize_streaming=True,
                                    attribution={"name": "Kyutai", "url": "https://kyutai.org"},
                                    description="Ultra-low latency streaming TTS")])

    def _run_generator(self, text_iterator, base_voice_name, audio_queue, loop, abort_event):
        tag_pattern = re.compile(r'\[([^\]]+)\]')
        current_voice_name = base_voice_name
        
        try:
            try:
                initial_v_state = self.voice_states.load(base_voice_name)
            except Exception as e:
                _LOGGER.warning(f"Using the default voice: {e}")
                initial_v_state = self.voice_states.load(CFG["voice"])
            current_v_state = initial_v_state

            generator = generate_sentences(
                german_numbers.apply_stream(markdown_cleanup.strip_stream(text_iterator()), CFG["language_code"]),
                language=CFG["language_code"],
                quick_yield_single_sentence_fragment=CFG["s2s_quick_yield"],
                minimum_sentence_length=CFG["s2s_min_sentence_len"],
                minimum_first_fragment_length=CFG["s2s_min_first_frag"],
                force_first_fragment_after_words=CFG["s2s_force_first_frag_words"],
                cleanup_text_links=True, 
                cleanup_text_emojis=True
            )
            
            for sentence in generator:
                if abort_event.is_set(): break
                
                # Extract tags to determine the voice for this sentence
                tags = tag_pattern.findall(sentence)
                if tags:
                    # Grab the first tag found in the sentence to set the emotion
                    tag = tags[0].strip().lower()
                    emotion_voice = f"{base_voice_name}_{tag}"
                    
                    if tag in ["normal", "default", "reset"]:
                        current_v_state = initial_v_state
                        current_voice_name = base_voice_name
                    else:
                        name = emotion_voice if emotion_voice in self.voice_states else tag
                        if name in self.voice_states:
                            try:
                                current_v_state = self.voice_states.load(name)
                                current_voice_name = name
                            except Exception as e:
                                _LOGGER.warning(f"Keeping the current voice, {name} could not be loaded: {e}")
                
                # Strip ALL tags from the text so they aren't spoken
                clean_sentence = tag_pattern.sub('', sentence).strip()
                if not clean_sentence: continue

                # Apply Phonetic Override
                if CFG["enable_phonetic_dict"] and PRONUNCIATION_DICT:
                    for target_word, phonetic_spelling in PRONUNCIATION_DICT.items():
                        clean_sentence = re.sub(
                            rf'\b{re.escape(target_word)}\b', 
                            phonetic_spelling, 
                            clean_sentence, 
                            flags=re.IGNORECASE
                        )

                _LOGGER.debug(f"Phraser yielded clean sentence: '{clean_sentence}' using voice: {current_voice_name}")
                
                # Generate the audio stream
                for chunk in self.model.generate_audio_stream(current_v_state, clean_sentence):
                    if abort_event.is_set(): break
                    future = asyncio.run_coroutine_threadsafe(audio_queue.put(to_pcm(chunk)), loop)
                    future.result() 
                    
        except Exception as e:
            _LOGGER.error(f"Generator Error: {e}")
        finally:
            if not abort_event.is_set():
                asyncio.run_coroutine_threadsafe(audio_queue.put(None), loop)

def load_everything(states, voices):
    """Loads the model, all own voices and the default voice. Runs in a worker thread."""
    voices.phase = f"Loading the language model {CFG['language']}"
    _LOGGER.info(f"Loading Pocket TTS model weights ({CFG['language']})...")
    states.model = model = TTSModel.load_model(language=CFG["language"])

    # Process pending .wav files on startup
    voices.phase = "Loading your own voices"
    if model.has_voice_cloning:
        requeue_cloned_wavs()
    for wav_path in CFG["voices_dir"].glob("*.wav"):
        if not is_configured_source(wav_path):
            _LOGGER.info(f"Found unprocessed wav on startup: {wav_path.name}")
            try:
                clone_voice(model, wav_path)
            except Exception as e:
                _LOGGER.error(f"Failed to process {wav_path.name} on startup: {e}")

    for path in CFG["states_dir"].glob("*.safetensors"):
        try:
            states[path.stem] = model.get_state_for_audio_prompt(str(path))
        except Exception as e:
            _LOGGER.error(f"Failed to load voice {path.stem}: {e}")
    voices.load_configured()

    # Built-in voices are loaded on first use, only the default voice has to be ready
    if CFG["voice"] not in states:
        _LOGGER.warning(f"Default voice '{CFG['voice']}' not found for {CFG['language']}, using 'alba'.")
        CFG["voice"] = "alba"
    voices.phase = f"Loading the default voice {CFG['voice']}"
    states.load(CFG["voice"])
    voices.phase = None
    _LOGGER.info(f"Ready! Default voice: {CFG['voice']}. Own voices: {', '.join(states.own()) or 'none'}. "
                 f"{len(BUILTIN_VOICES)} built-in voices are loaded on first use.")

async def announce(attempts=10):
    """Tells Home Assistant about this Wyoming server, so that it offers to set up the integration."""
    # Newer Supervisor versions offer a socket without a token, older ones only the API with a token
    socket_path, token = os.getenv("SUPERVISOR_SOCKET"), os.getenv("SUPERVISOR_TOKEN")
    if socket_path and os.path.exists(socket_path):
        url, headers = "http://localhost/discovery", {}
        connect = lambda: UnixConnector(path=socket_path)
    elif token:
        url, headers = "http://supervisor/discovery", {"Authorization": f"Bearer {token}"}
        connect = lambda: None
    else:
        _LOGGER.info("Not running as a Home Assistant add-on, skipping discovery.")
        return

    message = {"service": "wyoming", "config": {"uri": f"tcp://{socket.gethostname()}:{CFG['port']}"}}
    for attempt in range(1, attempts + 1):
        try:
            # Home Assistant connects right after the message, so the server has to be up
            _, writer = await asyncio.open_connection("127.0.0.1", CFG["port"])
            writer.close()
            async with ClientSession(connector=connect(), timeout=ClientTimeout(total=10)) as session:
                async with session.post(url, json=message, headers=headers) as response:
                    if response.status != 200:
                        raise RuntimeError(f"HTTP {response.status}: {(await response.text())[:200]}")
            _LOGGER.info(f"Announced to Home Assistant as {message['config']['uri']}")
            return
        except Exception as e:
            _LOGGER.debug(f"Discovery attempt {attempt} failed: {e}")
            error = e
            await asyncio.sleep(min(attempt, 5))
    _LOGGER.error(f"Could not announce to Home Assistant: {error}. Add the Wyoming integration by hand "
                  f"with host {socket.gethostname()} and port {CFG['port']}.")

async def main():
    _LOGGER.info(f"Starting Pocket TTS Streaming on port {CFG['port']}...")
    executor, loop = ThreadPoolExecutor(max_workers=4), asyncio.get_running_loop()
    observer = None

    try:
        states = VoiceStates()
        voices = VoiceManager(states)

        # Started first, to show the progress. A problem with the web page must not stop speech output
        try:
            runner = web.AppRunner(create_app(voices, executor), access_log=None)
            await runner.setup()
            await web.TCPSite(runner, "0.0.0.0", CFG["web_port"]).start()
        except OSError as e:
            _LOGGER.error(f"Web page not available: {e}")

        await loop.run_in_executor(executor, load_everything, states, voices)

        # Start threads and handlers
        observer = Observer()
        handler = VoiceFolderHandler(states.model, states, loop)
        for folder in {CFG["voices_dir"], CFG["states_dir"]}:
            observer.schedule(handler, str(folder))
        observer.start()

        announcement = asyncio.create_task(announce())  # Keeps a reference while it runs
        server = AsyncServer.from_uri(f"tcp://0.0.0.0:{CFG['port']}")
        await server.run(partial(PocketTTSHandler, states.model, states, executor))
        
    finally:
        _LOGGER.warning("Service shutting down...")
        if observer:
            observer.stop()
            observer.join()
        executor.shutdown()

if __name__ == "__main__":
    asyncio.run(main())
