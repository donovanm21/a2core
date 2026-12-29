// Button state is independent of the wall clock, network and framebuffer.
#pragma once
#include <linux/input.h>
#include <stdbool.h>
#include <stdint.h>

enum {
    IDLE_MS=30000, HOLD_MS=3000, COUNTDOWN_MS=650, FEEDBACK_MS=1500,
    DIM_LEVEL=4, NORMAL_LEVEL=76, MIN_LEVEL=12, MAX_LEVEL=180,
    SHUTDOWN_EXIT=42
};

struct controls {
    int level;
    bool off,held,power_down;
    int64_t idle_at,pressed_at,feedback_until;
};

static void wake(struct controls *c,int64_t now) {
    c->off=false;
    c->idle_at=now+IDLE_MS;
}

static void button(struct controls *c,unsigned code,int value,int64_t when) {
    if (code==KEY_POWER) {
        if (value==1 && !c->power_down) {
            c->power_down=true;
            c->pressed_at=when;
            c->feedback_until=0;
        } else if (value==0 && c->power_down) {
            c->power_down=false;
            // Once the countdown appears, releasing cancels and keeps the screen on.
            if (!c->off && when-c->pressed_at<COUNTDOWN_MS) c->off=true;
            else wake(c,when);
        }
    } else if (value==1 && !c->power_down &&
               (code==KEY_VOLUMEUP || code==KEY_VOLUMEDOWN)) {
        c->level+=code==KEY_VOLUMEUP ? 8 : -8;
        if (c->level<MIN_LEVEL) c->level=MIN_LEVEL;
        if (c->level>MAX_LEVEL) c->level=MAX_LEVEL;
        wake(c,when);
        c->feedback_until=when+FEEDBACK_MS;
    }
}

static bool countdown(const struct controls *c,int64_t now) {
    return c->power_down && now-c->pressed_at>=COUNTDOWN_MS;
}

static bool shutdown_due(const struct controls *c,int64_t now,bool still_pressed) {
    return c->power_down && now-c->pressed_at>=HOLD_MS && still_pressed;
}

static int light_level(const struct controls *c,int64_t now) {
    if (countdown(c,now)) return c->level;
    if (c->off) return 0;
    if (!c->held && now>=c->idle_at) return DIM_LEVEL;
    return c->level;
}
