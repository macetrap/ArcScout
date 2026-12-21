"""Read a six-team REBUILT broadcast banner for optional roster suggestions."""
import cv2 as cv
import numpy as np

from recognition import model, read_bumper


# Number centers in the six horizontal slots of a full-width banner. The
# video can put the graphics at either end, so locate the row by its text.
SLOTS = (.066, .172, .277, .750, .855, .961)


def number_boxes(image, slot, offset):
    width = image.shape[1]
    left = round((slot - .021) * width)
    right = round((slot + .021) * width)
    patch = image[:, left:right]
    blue, green, red = cv.split(patch)
    light = cv.min(blue, cv.min(green, red))
    spread = cv.subtract(cv.max(blue, cv.max(green, red)), light)
    ink = cv.inRange(light, 123, 255) & cv.inRange(spread, 0, 92)
    active = np.count_nonzero(ink, axis=1) >= max(2, width * .0019)
    kernel = np.ones((max(2, round(width * .0014)), 1), np.uint8)
    rows = cv.morphologyEx(active.astype(np.uint8)[:, None], cv.MORPH_CLOSE, kernel)
    for contour in cv.findContours(rows, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
        _, y, _, h = cv.boundingRect(contour)
        if not .006 * width <= h <= .015 * width:
            continue
        digits = ink[y:y+h]
        x, _, w, _ = cv.boundingRect(digits)
        if not 1.15 * h < w < 4.5 * h or abs(left+x+w/2 - slot*width) > .0045*width:
            continue
        tint = cv.mean(patch[y:y+h], mask=cv.bitwise_not(digits))
        if abs(tint[0] - tint[2]) < 32:
            continue
        side = 'red' if tint[0] < tint[2] else 'blue'
        yield left+x, offset+y, w, h, side


def find_banner(frame):
    height, width = frame.shape[:2]
    if width < 760 or width < height:
        return None
    depth = round(.28 * height)
    for top in (0, height-depth):
        patch = frame[top:top+depth]
        columns = [list(number_boxes(patch, slot, top)) for slot in SLOTS]
        for first in columns[0]:
            _, y, _, h, color = first
            row = [first]
            for i, column in enumerate(columns[1:], start=1):
                candidates = [box for box in column
                              if (i < 3) == (box[4] == color)
                              and abs(y-box[1]) < .35*h and abs(h-box[3]) < .38*h]
                if len(candidates) != 1:
                    break
                row.append(candidates[0])
            if len(row) == 6:
                return row
    return None


def slot_number(reader, frame, box):
    # Each proposed number must survive a change in the crop boundary.
    # Resolve tiny broadcast digits on a larger local patch.
    x, y, w, h, side = box
    left = max(0, x-w//2)
    top = max(0, y-h//2)
    patch = frame[top:y+2*h, left:x+2*w]
    scale = 2 if w < 28 or h < 10 else 1
    if scale > 1:
        patch = cv.resize(patch, None, fx=scale, fy=scale, interpolation=cv.INTER_CUBIC)
    u = (x+w/2-left)*scale
    v = (y+h/2-top)*scale
    votes = []
    bounds = set()
    for factor in (1., .89, 1.09):
        bw, bh = w*scale*factor, h*scale*factor
        crop = (round(u-.75*bw), round(v-.75*bh), round(u+.75*bw), round(v+.75*bh))
        if crop in bounds:
            continue
        bounds.add(crop)
        read = read_bumper(reader, patch, (u,v,bw,bh), side, {})
        if not read:
            continue
        if read[0] in votes:
            return read[0]
        votes.append(read[0])
    return None


def read_roster(frame):
    boxes = find_banner(frame)
    if not boxes:
        return None
    reader = model('digits')
    if not reader:
        return None
    result = {'red': [], 'blue': []}
    used = set()
    for box in boxes:
        number = slot_number(reader, frame, box)
        if not number or number in used:
            return None
        result[box[4]].append(number)
        used.add(number)
    return result
