import json
from pathlib import Path

from replay.replay_files.replay_models import ReplayFrame, replay_frame_to_dict

from replay.replay_files.replay_models import (
    ReplayFrame,
    ReplaySession,
    replay_frame_to_dict,
    replay_frame_from_dict,
    replay_session_to_dict,
    replay_session_from_dict,
)

def append_replay_frame(file_path: str | Path, frame: ReplayFrame) -> None:
    if not isinstance(frame, ReplayFrame):
        raise ValueError("frame must be a ReplayFrame type")

    frame_dict = replay_frame_to_dict(frame)
    frame_json = json.dumps(frame_dict)

    path = Path(file_path)

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(frame_json + "\n")


def load_replay_frames(file_path: str | Path) -> list[ReplayFrame]:
    path = Path(file_path)
    frames = []

    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue

            frame_dict = json.loads(line)
            frame = replay_frame_from_dict(frame_dict)
            frames.append(frame)

    return frames


def write_replay_session(file_path: str | Path, session: ReplaySession) -> None:
    if not isinstance(session, ReplaySession):
        raise ValueError("session must be a ReplaySession")

    path = Path(file_path)

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        raise FileExistsError(f"session file already exists: {path}")

    session_dict = replay_session_to_dict(session)

    with path.open("w", encoding="utf-8") as file:
        json.dump(session_dict, file, indent=2)


def load_replay_session(file_path: str | Path) -> ReplaySession:
    path = Path(file_path)

    with path.open("r", encoding="utf-8") as file:
        session_dict = json.load(file)

    return replay_session_from_dict(session_dict)