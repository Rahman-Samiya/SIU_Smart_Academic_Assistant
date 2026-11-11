"""Seat plans: where each student sits inside an exam room.

A room's exam seats are laid out in rows of benches (row A at the front). When two courses
share a room they alternate by column, so the students on either side of anyone sit a
different paper. A room at most half full is filled in a checkerboard pattern. Within a
course, students are seated by student ID (roll order) or shuffled (random strategy,
seeded so a re-run gives the same plan).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Seat:
    course_id: int
    student_id: int
    row: int  # 0 = front
    col: int  # 0 = left, seen from the front
    seat_no: str  # e.g. "B-3"


def layout(seats: int) -> tuple[int, int]:
    """(rows, columns) for a room with this many exam seats."""
    cols = 4 if seats <= 24 else 6 if seats <= 40 else 8 if seats <= 64 else 10
    return math.ceil(seats / cols), cols


def seat_label(row: int, col: int) -> str:
    letters = ""
    n = row
    while True:
        letters = chr(65 + n % 26) + letters
        n = n // 26 - 1
        if n < 0:
            break
    return f"{letters}-{col + 1}"


def seat_room(seats: int, groups: list[tuple[int, list[int]]]) -> list[Seat]:
    """groups: (course id, ordered student ids) placed in this room. Two courses at most."""
    rows, cols = layout(seats)
    if len(groups) == 1:
        lanes = [list(range(cols))]
    else:
        lanes = [[c for c in range(cols) if c % len(groups) == k] for k in range(len(groups))]
    out: list[Seat] = []
    for (course_id, students), lane in zip(groups, lanes):
        # Row by row, left to right inside this course's columns (front rows first). When the room
        # isn't full, a checkerboard comes first so no two students of the paper sit next to or
        # behind each other.
        positions = [(r, c) for r in range(rows) for c in lane if r * cols + c < seats]
        if len(students) <= (len(positions) + 1) // 2:
            step = len(groups)
            positions.sort(key=lambda rc: ((rc[0] + rc[1] // step) % 2, rc[0], rc[1]))
        if len(students) > len(positions):
            raise ValueError(f"room has {len(positions)} seats for course {course_id}, needs {len(students)}")
        for sid, (r, c) in zip(students, positions):
            out.append(Seat(course_id, sid, r, c, seat_label(r, c)))
    return out


def order_students(student_ids: list[int], student_no: dict[int, str], strategy: str, seed: int) -> list[int]:
    ordered = sorted(student_ids, key=lambda s: student_no.get(s, str(s)))
    if strategy == "random":
        random.Random(seed).shuffle(ordered)
    return ordered


def seat_plan(alloc: dict[int, list[tuple[int, int]]], room_seats: dict[int, int],
              students: dict[int, list[int]]) -> dict[int, list[Seat]]:
    """Seat every course of one slot. alloc: course -> [(room, seats)] with rooms in a stable order;
    students: course -> ordered student ids. Returns room id -> seats."""
    per_room: dict[int, list[tuple[int, list[int]]]] = {}
    for cid in sorted(alloc):
        queue = list(students.get(cid, []))
        for rid, n in alloc[cid]:
            chunk, queue = queue[:n], queue[n:]
            per_room.setdefault(rid, []).append((cid, chunk))
    return {rid: seat_room(room_seats[rid], groups) for rid, groups in per_room.items()}
