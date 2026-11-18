from pathlib import Path

from pydantic import ValidationError

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.domain.rubric import Rubric
from litgleaner.domain.topic import Topic
from litgleaner.infra.atomic_file import atomic_write, read_optional, write_with_backup
from litgleaner.infra.topic_files import TopicFiles


def save_rubric_files(
    directory: Path, before: Topic, after: Topic, rubric: Rubric, expected: Rubric | None
) -> None:
    path = directory / "rubrics" / f"{rubric.id}.json"
    previous = read_optional(path, "无法读取评分准则文件")
    try:
        on_disk = Rubric.model_validate_json(previous) if previous is not None else None
    except ValidationError as error:
        raise InvalidRequest("磁盘上的评分准则文件无效，请修正后重试") from error
    if on_disk != expected:
        raise InvalidRequest("磁盘上的评分准则已变更，请重新加载配置后重试")
    if on_disk == rubric and before == after:
        return
    try:
        write_with_backup(path, (rubric.model_dump_json(indent=2) + "\n").encode(), previous)
        if before != after:
            try:
                TopicFiles(directory / "topics").update(before, after)
            except (ConfigError, InvalidRequest):
                if previous is None:
                    path.unlink()
                else:
                    atomic_write(path, previous)
                raise
    except OSError as error:
        raise ConfigError("无法保存评分准则，请检查配置目录权限") from error
