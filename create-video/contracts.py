"""Trusted authored examples. No imports or rules supplied by generated scripts."""


def for_story(story):
    from weights import STORY

    keys = ("topic", "format", "length")
    if not all(story.get(k) == STORY[k] for k in keys):
        return None
    scenes = story.get("scenes", [])
    if len(scenes) != len(STORY["scenes"]) or any(
        shot.get("shot") != i or "art" in shot for i, shot in enumerate(scenes)
    ):
        return None
    import weights_checks

    return weights_checks
