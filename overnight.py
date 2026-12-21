import os
import random
import time
import urllib.parse
import subprocess
import vlc

#
# overnight.py
# be sure you do a "pip3 install python-vlc" or you will get errors about a missing vlc module
#
# Python script for MacOS with VLC
# From a folder of MP3 stereostim files, loads them into a randomized VLC playlist
# and then plays for x minutes, sleeps for y minutes, ramps up from 0 to target in z minutes
# These configuration settings make it useful for overnight usage (locked duration of several hours, for example)

# ================= CONFIGURATION =================
MUSIC_FOLDER = "/Users/YOURNAME/Documents/untitled folder/c"  # Update this path

PLAY_DURATION_SECONDS = 15 * 60     # Play for 15 minutes
QUIET_DURATION_SECONDS = 45 * 60    # Pause for 45 minute sleep period
RAMP_DURATION_SECONDS = 5 * 60      # Fade in/ramp up over 5 minutes wake-up
TARGET_SYSTEM_VOLUME = 100          # Target macOS volume percentage (0-100)
# =================================================


def prevent_macos_sleep() -> subprocess.Popen:
    """
    Launches macOS `caffeinate` tied to this Python process's PID.
    Keeps the Mac awake during both playback and quiet-time intervals,
    and automatically exits when this Python script terminates.
    """
    pid = os.getpid()
    return subprocess.Popen(["caffeinate", "-i", "-w", str(pid)])


def get_macos_system_volume() -> int:
    """Returns the current macOS system output volume (0-100)."""
    result = subprocess.run(
        ["osascript", "-e", "output volume of (get volume settings)"],
        capture_output=True,
        text=True,
        check=True
    )
    return int(result.stdout.strip())


def set_macos_system_volume(volume: int) -> None:
    """Sets the macOS system output volume (0-100) and ensures it is unmuted."""
    clamped_vol = max(0, min(100, int(volume)))
    subprocess.run(
        ["osascript", "-e", f"set volume output volume {clamped_vol} without output muted"],
        check=True
    )


def get_mp3_files(folder: str) -> list[str]:
    """Returns a randomized list of full paths to MP3 files in the folder."""
    if not os.path.isdir(folder):
        raise FileNotFoundError(f"Folder not found: {folder}")
    
    files = [
        os.path.join(folder, f)
        for f in os.listdir(folder)
        if f.lower().endswith(".mp3")
    ]
    random.shuffle(files)
    return files


def on_track_changed(event, media_player: vlc.MediaPlayer) -> None:
    """Callback triggered by libVLC whenever the active media track changes."""
    media = media_player.get_media()
    if media:
        mrl = media.get_mrl()
        decoded_path = urllib.parse.unquote(urllib.parse.urlparse(mrl).path)
        filename = os.path.basename(decoded_path)
        print(f"Now Playing: {filename}")


def ramp_system_volume_up(duration: int, target_volume: int) -> tuple[int, int]:
    """
    Smoothly increases macOS system volume from 0% to `target_volume` over `duration` seconds.
    Aborts early if macOS system volume is manually adjusted.
    Returns (elapsed_seconds, locked_volume).
    """
    steps = duration
    start_time = time.monotonic()

    set_macos_system_volume(0)
    expected_sys_vol = get_macos_system_volume()

    print(f"Ramping macOS system volume from 0% to {target_volume}% over {duration} seconds...")
    
    for step in range(1, steps + 1):
        time.sleep(1)

        current_sys_vol = get_macos_system_volume()
        if abs(current_sys_vol - expected_sys_vol) > 1:
            print(f"Manual system volume change detected (expected ~{expected_sys_vol}%, found {current_sys_vol}%).")
            print(f"Stopping ramp and locking volume at {current_sys_vol}%...")
            return int(time.monotonic() - start_time), current_sys_vol

        next_vol = int((step / steps) * target_volume)
        set_macos_system_volume(next_vol)
        expected_sys_vol = get_macos_system_volume()

    return int(time.monotonic() - start_time), expected_sys_vol


def play_with_volume_lock(duration: int, locked_volume: int) -> None:
    """
    Waits for `duration` seconds while continuously monitoring macOS system volume.
    If the system volume changes or is muted, immediately reverts it back to `locked_volume`.
    """
    if duration <= 0:
        return

    print(f"Continuing playback for {duration} more seconds (Volume locked at {locked_volume}%)...")
    end_time = time.monotonic() + duration

    while time.monotonic() < end_time:
        current_vol = get_macos_system_volume()
        # Revert if volume deviates beyond macOS's +/- 1 hardware rounding step
        #if abs(current_vol - locked_volume) > 1:
        if (current_vol < locked_volume):
            print(f"Volume DOWN change detected ({current_vol}%). Reverting back to {locked_volume}%...")
            set_macos_system_volume(locked_volume)
            # Re-read actual hardware-rounded level to prevent unnecessary loop triggers
            locked_volume = get_macos_system_volume()
        elif (current_vol > locked_volume):
            print(f"Allowing increase in system volume from {locked_volume}% to {current_vol}%...")
            locked_volume = get_macos_system_volume()

        # Poll every 0.5 seconds without overshooting end_time
        sleep_chunk = min(0.5, max(0.0, end_time - time.monotonic()))
        if sleep_chunk > 0:
            time.sleep(sleep_chunk)


def main():

    # Sleep for 10 minutes to let you get yourself locked in before things get interesting.
    time.sleep(10*60)
    
    mp3_files = get_mp3_files(MUSIC_FOLDER)
    if not mp3_files:
        print(f"No MP3 files found in {MUSIC_FOLDER}")
        return

    print(f"Found {len(mp3_files)} MP3 files (shuffled).")

    # Prevent Mac from sleeping while this script is active
    caffeinate_proc = prevent_macos_sleep()
    print("Sleep prevention active (caffeinate).")

    # Initialize libVLC instance and MediaListPlayer
    vlc_instance = vlc.Instance()
    list_player = vlc_instance.media_list_player_new()
    media_list = vlc_instance.media_list_new(mp3_files)

    list_player.set_media_list(media_list)
    list_player.set_playback_mode(vlc.PlaybackMode.loop)

    # Lock internal libVLC player volume at 100%
    media_player = list_player.get_media_player()
    media_player.audio_set_volume(100)

    # Register event listener to announce each track as it starts
    event_manager = media_player.event_manager()
    event_manager.event_attach(
        vlc.EventType.MediaPlayerMediaChanged,
        on_track_changed,
        media_player
    )

    try:
        cycle = 1
        while True:
            print(f"\n--- Cycle {cycle}: Starting Playback ---")
            set_macos_system_volume(0)
            media_player.audio_set_volume(100)

            if cycle == 1:
                list_player.play()
            else:
                list_player.set_pause(0)

            # Ramp volume up and capture both elapsed time and the resulting volume to lock
            actual_ramp_seconds, locked_volume = ramp_system_volume_up(
                RAMP_DURATION_SECONDS, TARGET_SYSTEM_VOLUME
            )

            # Hold playback for remaining time while preventing any volume adjustments
            remaining_play_time = max(0, PLAY_DURATION_SECONDS - actual_ramp_seconds)
            play_with_volume_lock(remaining_play_time, locked_volume)

            print(f"Pausing playback for {QUIET_DURATION_SECONDS} seconds of quiet time...")
            list_player.set_pause(1)
            set_macos_system_volume(0)
            time.sleep(QUIET_DURATION_SECONDS)

            cycle += 1

    except KeyboardInterrupt:
        print("\nStopping playback and exiting...")
    finally:
        list_player.stop()
        caffeinate_proc.terminate()


if __name__ == "__main__":
    main()
