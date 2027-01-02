"""자동 테스트에서만 쓰는 가짜 교재. 실제 교재의 문장은 넣지 않는다."""

from contents.manual_parser import Line, Manual

BOOKS = {
    "mat": Manual("Synthetic Mat Notes", 3, codes=("F01", "O01", "O02"), guides=((1, 1),)),
    "reformer": Manual("Synthetic Reformer Notes", 3, first_motion="press b", guides=((2, 2),)),
}


def lines(text):
    """"> "로 시작하는 줄은 앞 줄에 이어지는 줄이다."""
    return [Line(line.removeprefix("> "), not line.startswith("> ")) for line in text.strip().splitlines()]


def mat_motion(title, called="", primary="Alpha muscle", movement="IN Lift.\nEX Lower.", caution="Stay slow.",
               mistake="The box tips.", regression="Do less.", checks="", version=""):
    head = "\n".join(part for part in ("FIRST PART", title, called and f"Also called {called}", version) if part)
    return [lines(f"""{head}
Exercise Focus & Anatomy
Purpose Practise {title}.
Primary {primary}
Assisting Beta muscle
Stabilising Gamma muscle
Repetitions Two rounds.
Photo caption
Mat Setup
Use a flat mat.
Starting Position
Sit still.
Movement & Breathing
{movement}
Finishing Cues
Rest.
{checks}"""), lines(f"""Caution
{caution}
Common mistake {mistake}
Correction Hold it level.
Variations
Regression {regression}
Progression Do more.
Key Positions
REFERENCE · B1.1
Teaching Cue
Move like a door.
Another Way to Say It
Move like a gate.""")]


def reformer_motion(title, spring="B2", regression="Do less."):
    first, second = mat_motion(title, regression=regression)
    first = [Line("Equipment Setup") if line.text == "Mat Setup" else line for line in first[1:]]
    index = [line.text for line in first].index("Equipment Setup") + 1
    first.insert(index, Line(f"Spring {spring} Footbar 3 Headrest —"))
    second = [line for line in second if not line.text.startswith("Progression ")]
    return [first, [*second, *lines("Spring & setup check\nTry a short push.\nWhat to watch\nWatch the box.")]]


def mat_pages():
    return [
        lines("MAT GUIDE\nHow to read\nStop when it hurts."),
        *mat_motion("Paper Fold", called="Fold", primary="Alpha muscle, delta muscles"),
        *mat_motion("The Kite Turn", called="Kite 1 (legacy)", movement="Stand tall.\nIN Turn\n> slowly.\nEX Return.",
                    version="Sample version. See F01 first.",
                    regression="Use Paper Fold (F01).", checks="Practical check: agree the\n> range first."),
        *mat_motion("Kite Turn 2", primary="Delta muscle", regression="Use O01, as in photo MAT-O02.",
                    caution="Protect the wrists.", mistake="The elbow sinks."),
    ]


def reformer_pages():
    return [
        lines("01 PUSH WORK 3\nPress A 3"),
        lines("GUIDE\nREVIEW | TEAM APPROVAL PENDING\nHow to set up\nCheck the lock."),
        *reformer_motion("Press A"),
        *reformer_motion("Press – B", spring="R2+Y3", regression="Go back to page 3."),
        *reformer_motion("Long Glide"),
    ]
