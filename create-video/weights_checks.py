"""Only the authored Indus weights film. Never part of generic video evaluation."""

import re
from observations import observe as record


def observe(name, **fields):
    return record(name, scope="This film", **fields)


BRIEF = [
    "Keep captions clear of the main artwork.",
    "Give viewers time to solve the puzzle before revealing the answer.",
    "Check legibility, spacing and clarity against the actual frames. Flag any conflicts.",
]


def preflight(story):
    pair_check(story)
    sale_check(story)
    reveal_check(story)


def prepare(story, speech):
    layout = dict(
        y=[1056] * len(story["scenes"]),
        font=68,
        width=720,
        tray_y=812,
        inset=24,
        counter=108,
    )
    for i in (4, 5, 6, 7, 12, 16, 17):
        if i < len(layout["y"]):
            layout["y"][i] = 110
    layout["offsets"] = [162 if v == 110 else 0 for v in layout["y"]]
    layout.update(purchase_timing())
    layout["macro"] = [1, 9, 11, 14, 15]
    check_reveal(layout)
    check_layout(layout)
    check_coverage(story, layout, speech)
    return layout


def check_layout(layout):
    from lessons import records

    with observe(
        "Does every caption stay in a reserved band outside the artwork?",
        rules=[r["id"] for r in records() if r["kind"] == "layout"],
    ) as row:
        y = layout["y"]
        row["evidence"] = (
            f"Caption centers {min(y)}–{max(y)} px · target font {layout['font']} px · stage width {layout['width']} px"
        )
        clearance = (
            min((v for v in y if v > 500), default=1056)
            - layout.get("tray_y", 966)
            - 40
            - layout["font"] // 2
        )
        row["evidence"] += f" · tray clearance {clearance}px"
        if "radius" in layout:
            # Linear travel and radius mean the extrema occur at the endpoints.
            top = min(
                layout["center"] - layout["lift"] - 0.47 * layout["radius"],
                layout["center"] - layout["radius"],
            )
            row["evidence"] += f" · stone top ≥ {top:.0f}px"
            if top < 194 or layout["radius"] > 330:
                raise SystemExit(
                    "LOOPBACK[Code] Keep the moving stone inside the pan shot below the counter"
                )
        if layout.get("inset", 24) < 20 or layout.get("counter", 134) > 140:
            raise SystemExit(
                "LOOPBACK[Code] The scale or counter crosses the safe margin"
            )
        if clearance < 90:
            raise SystemExit(
                "LOOPBACK[Code] Leave at least 90px between the tray labels and captions"
            )
        offsets = layout.get("offsets", [0] * len(y))
        if (
            len(offsets) != len(y)
            or any(
                not (
                    0 <= dy <= 166
                    and (
                        1048 <= v <= 1072
                        and dy == 0
                        or 96 <= v <= 120
                        and v + layout["font"] // 2 + 10 <= dy
                    )
                )
                for v, dy in zip(y, offsets)
            )
            or layout["font"] < 60
            or layout["width"] != 720
        ):
            raise SystemExit(
                "LOOPBACK[Code] Keep captions inside the reserved band above or below the stage"
            )


def check_coverage(story, layout, speech):
    from lessons import records
    import io, wave, zipfile

    with observe(
        "Does the wide balance view stay below 40% of screen time?",
        rules=[r["id"] for r in records() if r["kind"] == "coverage"],
    ) as row:
        durations = []
        with zipfile.ZipFile(speech) as z:
            for i in range(len(story["scenes"])):
                with wave.open(io.BytesIO(z.read(f"{i:03d}.wav"))) as f:
                    durations.append(f.getnframes() / f.getframerate())
        gap = (story["length"] - sum(durations)) / len(durations)
        fractions = {
            0: 1,
            1: 1,
            5: 1,
            6: 1,
            7: 0.52,
            9: 1,
            10: 0,
            11: 0,
            12: 0,
            13: 0,
            14: 1,
            15: 1,
            16: 0.52,
            17: 1,
            19: 1,
        }
        wide = sum(
            (durations[i] + gap) * frac
            for i, frac in fractions.items()
            if i not in layout["macro"]
        )
        row["evidence"] = (
            f"Planned wide shots {wide:.1f}s of {story['length']}s, using recorded scene lengths"
        )
        if wide >= 0.4 * story["length"]:
            raise SystemExit(
                "LOOPBACK[Code] Vary repeated wide shots. " + row["evidence"]
            )
        return wide


def check_reveal(layout):
    """One schedule drives the choice highlights and the transfer onto the pan."""

    with observe("Can the viewer answer before the weights move?") as row:
        answer = layout["answer"]
        four, one = layout["moves"][1:]
        row["evidence"] = f"Answer at shot {answer}, four moves at {four}, one at {one}"
        if answer != 13 or not answer <= four < one <= 14 - 0.54:
            raise SystemExit(
                "LOOPBACK[Code] Keep the three choices neutral until the answer, then land both weights before the cut"
            )


def purchase_timing():
    return dict(answer=13, moves=(11.04, 13.03, 13.35))


def pair_check(story):
    if "pairs" not in story:
        return
    with observe("Do the same weights reach the scale?") as row:
        left, right = story["pairs"]
        row["evidence"] = f"Close-up {left} · first weighing {right}"
        if left != right or left[0] != 2 * left[1] or left[1] <= 0:
            raise SystemExit("The stones change between the close-up and the weighing")


def sale_check(story):
    if "sale" not in story:
        return
    with observe("Does the same bead count survive the sale?") as row:
        contract = story["sale"]
        counted = contract["rows"] * contract["per_row"]
        row["evidence"] = (
            f"{counted} on the pan + {contract['missing']} missing vs {sum(contract['weights'])} on the scale"
        )
        if (
            counted + contract["missing"] != sum(contract["weights"])
            or counted != sum(contract["weights"][:-1])
            or counted != contract["opening"]
        ):
            raise SystemExit("The bead count changes between the opening and payoff")


def reveal_check(story):
    """Guard the directed thirteen-unit puzzle against known verbal spoilers."""
    if story.get("sale", {}).get("weights") != [8, 4, 1]:
        return
    with observe("Is the missing weight kept secret until the answer?") as row:
        for i, scene in enumerate(story["scenes"][10:13], 10):
            words = " ".join(re.findall(r"\w+", scene["line"].casefold()))
            if re.search(
                r"\b(?:(?:set|leave|omit|skip|exclude|ignore|discard|remove|drop|avoid|put) (?:out )?(?:the )?(?:two|2)|(?:four|4) (?:and|plus|with) (?:one|1)|(?:one|1) (?:and|plus|with) (?:four|4))\b",
                words,
            ):
                row["evidence"] = f"Shot {i} names the solution before shot 13"
                raise SystemExit(row["evidence"])
        row["evidence"] = "No known verbal spoiler in shots 10–12"
