#include <assert.h>
#include "../screen/controls.h"

int main(void) {
    struct controls c={.level=NORMAL_LEVEL};
    wake(&c,0);
    assert(light_level(&c,29999)==76 && light_level(&c,30000)==4);
    button(&c,KEY_POWER,0,31000); // release from before service start
    assert(!c.off);
    button(&c,KEY_POWER,1,32000);
    button(&c,KEY_POWER,0,32100);
    assert(light_level(&c,65000)==0);
    button(&c,KEY_POWER,1,66000);
    button(&c,KEY_POWER,0,66100);
    assert(light_level(&c,66100)==76);
    button(&c,KEY_POWER,1,67000);
    button(&c,KEY_POWER,0,67100);
    wake(&c,68000);
    assert(light_level(&c,68000)==76);
    button(&c,KEY_VOLUMEUP,1,70000);
    button(&c,KEY_VOLUMEUP,2,70100);
    button(&c,KEY_VOLUMEUP,0,70200);
    assert(c.level==84 && light_level(&c,100000)==4);
    wake(&c,100010);
    assert(light_level(&c,100010)==84);
    for (int i=0;i<50;i++) button(&c,KEY_VOLUMEDOWN,1,101000+i);
    assert(c.level==MIN_LEVEL);
    for (int i=0;i<50;i++) button(&c,KEY_VOLUMEUP,1,102000+i);
    assert(c.level==MAX_LEVEL);
    button(&c,KEY_POWER,1,103000);
    assert(!countdown(&c,103649) && countdown(&c,103650));
    assert(!shutdown_due(&c,105999,true));
    button(&c,KEY_POWER,0,105999);
    assert(!shutdown_due(&c,106000,true) && !c.off);
    button(&c,KEY_POWER,1,110000);
    button(&c,KEY_POWER,2,111000);
    assert(!shutdown_due(&c,113000,false));
    assert(shutdown_due(&c,113000,true));
}
