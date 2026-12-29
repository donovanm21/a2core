#!/usr/bin/env python3
"""Measure ten minutes from the 97 -> 96 crossing in release 10 USB logs."""
import argparse
import csv
from itertools import groupby, pairwise


def held(row):
    return (row['usb'] == '1' and '[inhibit-charge]' in row['mode'] and
            row['status'] == 'Not charging' and row['watchdog'] == 'normal')


def windows(rows):
    for holding, group in groupby(rows, held):
        if not holding:
            continue
        samples = list(group)
        if int(samples[0]['pct']) != 98:
            continue
        start = None
        mah = 0
        for prev, curr in pairwise(samples):
            dt = int(curr['uptime_s']) - int(prev['uptime_s'])
            if not 0 < dt <= 35 or int(curr['uA']) <= 0:
                break
            if start is None:
                if int(curr['pct']) > 96:
                    continue
                if int(curr['pct']) != 96:
                    break
                start = curr
                continue
            mah += dt * (int(prev['uA']) + int(curr['uA'])) / 7_200_000
            elapsed = int(curr['uptime_s']) - int(start['uptime_s'])
            if elapsed >= 600:
                yield start['utc'], elapsed, 96 - int(curr['pct']), mah
                break


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('csv', type=argparse.FileType('r'))
    args = cli.parse_args()
    results = list(windows(csv.DictReader(args.csv)))
    if not results:
        raise SystemExit('No complete, uninterrupted discharge window')
    for utc, seconds, points, mah in results:
        print(f'{utc}  {seconds} s  {points} points lost  {mah:.2f} mAh out')
