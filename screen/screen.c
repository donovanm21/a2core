// Full-screen status display for the A2 Core's simpledrm framebuffer.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <ifaddrs.h>
#include <linux/fb.h>
#include "controls.h"
#include <linux/kd.h>
#include <math.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/statvfs.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

enum { W=540, H=960 };
// Index the generated font tables independently of the panel dimensions.
enum { CLOCK_FONT, DATE_FONT, BIG, MID, BODY, TAG, FONT_COUNT };
enum { WHITE=0xf3f7ff, MINT=0x64e4cf, MUTED=0xa5b6ce, AMBER=0xffc58b };
extern const uint8_t wallpaper[], atlas[];
static uint32_t bg[H][W], screen[H][W], previous[H][W];
struct glyph { int8_t x,y; uint8_t w,h,advance,alpha[]; };
static const struct glyph *fonts[FONT_COUNT][96];

static void init_art(void) {
    const uint8_t *p = atlas;
    for (int i=0; i<FONT_COUNT; i++) for(int j=0; j<96; j++) {
        const struct glyph *g=(const struct glyph *)p;
        fonts[i][j]=g;
        p+=sizeof(*g)+g->w*g->h;
    }
    p=wallpaper;
    for (int y=0; y<H; y++) for (int x=0; x<W; x++,p+=3)
        bg[y][x]=0xff000000u | (p[0]<<16) | (p[1]<<8) | p[2];
}

static void pixel(int x,int y,uint32_t ink,unsigned alpha) {
    if ((unsigned)x>=W || (unsigned)y>=H || !alpha) return;
    uint32_t under=screen[y][x], c=0xff000000u;
    for (int shift=0; shift<=16; shift+=8) {
        unsigned v=(((ink>>shift)&255)*alpha+((under>>shift)&255)*(255-alpha)+127)/255;
        c|=v<<shift;
    }
    screen[y][x]=c;
}

static void pill(int x,int y,int w,int h,uint32_t ink) {
    float r=h*.5f;
    for (int i=0;i<w;i++) for (int j=0;j<h;j++) {
        float dx=fmaxf(0,fabsf(i+.5f-w*.5f)-(w*.5f-r)), dy=j+.5f-r;
        float edge=r+.5f-sqrtf(dx*dx+dy*dy);
        if (edge>0) pixel(x+i,y+j,ink,edge>=1?255:(unsigned)(edge*255));
    }
}

static int draw(int x,int baseline,int font,uint32_t ink,const char *s) {
    int left=x;
    for (; *s; s++) {
        unsigned char c=*s;
        if (c==0xc2 && (unsigned char)s[1]==0xb0) { c=127; s++; }
        else if (c<32 || c>126) { c='?'; while ((s[1]&0xc0)==0x80) s++; }
        const struct glyph *g=fonts[font][c-32];
        if (baseline>0) for(int j=0;j<g->h;j++) for(int i=0;i<g->w;i++)
            pixel(x+i+g->x,baseline+g->y+j,ink,g->alpha[j*g->w+i]);
        x+=g->advance;
    }
    return x-left;
}
static int width(int font,const char *s) { return draw(0,0,font,0,s); }
static void centered(int y,int font,const char *s) {
    draw((W-width(font,s))/2,y,font,0xffffff,s);
}
static void right(int y,int font,uint32_t ink,const char *s) {
    draw(506-width(font,s),y,font,ink,s);
}
static void fitted(int x,int y,int space,const char *s) {
    char copy[128];
    int font=BIG;
    while (font<TAG && width(font,s)>space) font++;
    if (width(font,s)>space) {
        snprintf(copy,sizeof(copy),"%.120s",s);
        size_t len=strlen(copy);
        while (len && width(font,copy)+width(font,"...")>space) copy[--len]=0;
        strcat(copy,"...");
        s=copy;
    }
    draw(x,y,font,WHITE,s);
}

struct status {
    char host[72],alarm[16];
    long deadline;
    char ssid[100], address[INET_ADDRSTRLEN], kernel[80];
    char code[13], fingerprint[65];
    char stage[16], hotspot[32], key[32], apcert[65];
    long capacity, current, temp, uptime;
    bool ssh, wifi, paused;
    double memory, storage, disk_free;
};

#define UNKNOWN (-9999999L)
static long number(const char *path) {
    FILE *f=fopen(path,"r");
    long v;
    if (!f) return UNKNOWN;
    if (fscanf(f,"%ld",&v)!=1) v=UNKNOWN;
    fclose(f);
    return v;
}

static bool listening(const char *path) {
    FILE *f=fopen(path,"r");
    if (!f) return false;
    char line[512];
    unsigned port,state;
    bool found=false;
    while (fgets(line,sizeof(line),f)) {
        if (sscanf(line," %*d: %*[^:]:%x %*s %x",&port,&state)==2 && port==22 && state==10) {
            found=true; break;
        }
    }
    fclose(f);
    return found;
}

static void network(struct status *s) {
    static long last_ssid=-90;
    bool was_connected=s->wifi;
    s->address[0]=0;
    s->wifi=number("/sys/class/net/wlan0/carrier")==1;
    struct ifaddrs *list=NULL;
    if (s->wifi && getifaddrs(&list)==0) {
        for (struct ifaddrs *a=list;a;a=a->ifa_next)
            if (a->ifa_addr && a->ifa_addr->sa_family==AF_INET && !strcmp(a->ifa_name,"wlan0")) {
                inet_ntop(AF_INET,&((struct sockaddr_in*)a->ifa_addr)->sin_addr,s->address,sizeof(s->address));
                break;
            }
        freeifaddrs(list);
    }
    if (!s->wifi) s->ssid[0]=0;
    if (s->wifi && (!was_connected || s->uptime-last_ssid>=(*s->ssid?30:5))) {
        // Read only the active SSID from NetworkManager's cache, never its key.
        FILE *f=popen("LC_ALL=C /usr/bin/nmcli -w 3 -t -e no -f IN-USE,SSID device wifi list ifname wlan0 --rescan no","r");
        s->ssid[0]=0;
        if (f) {
            char line[256];
            while(fgets(line,sizeof(line),f)) if (!strncmp(line,"*:",2)) {
                line[strcspn(line,"\r\n")]=0;
                snprintf(s->ssid,sizeof(s->ssid),"%.99s",line+2);
            }
            pclose(f);
        }
        last_ssid=s->uptime;
    }
    s->ssh=listening("/proc/net/tcp") || listening("/proc/net/tcp6");
}

#define FG "/sys/class/power_supply/s2mu005-fg/"
static void read_hex(const char *path, char *value, size_t size) {
    FILE *f=fopen(path,"r");
    if (!f || !fgets(value,size,f) || strspn(value,"0123456789abcdefABCDEF")!=size-1)
        value[0]=0;
    if (f) fclose(f);
}

static void read_status(struct status *s) {
    read_hex("/etc/a2core-console/setup-code",s->code,sizeof(s->code));
    read_hex("/etc/a2core-console/fingerprint",s->fingerprint,sizeof(s->fingerprint));
    s->stage[0]=0;
    FILE *display=fopen("/run/a2core-wifi/display","r");
    if (display) {
        int n=fscanf(display,"%15s %31s %31s %64s",s->stage,s->hotspot,s->key,s->apcert);
        if (n!=4 && strcmp(s->stage,"joining")) strcpy(s->stage,"retry");
        fclose(display);
    }
    s->capacity=number(FG "capacity");
    s->current=number(FG "current_now");
    s->temp=number(FG "temp");
    s->paused=false;
    if (number("/sys/class/power_supply/a2core-charger/online")==1) {
        FILE *mode=fopen("/sys/class/power_supply/a2core-charger/charge_behaviour","r");
        if (mode) {
            char line[80];
            s->paused=fgets(line,sizeof(line),mode) && strstr(line,"[inhibit-charge]");
            fclose(mode);
        }
    }
    s->uptime=number("/proc/uptime");
    network(s);
    s->memory=s->storage=-1;
    FILE *f=fopen("/proc/meminfo","r");
    if (f) {
        long total=0,avail=-1;
        char line[256];
        while (fgets(line,sizeof(line),f)) {
            if (sscanf(line,"MemTotal: %ld",&total)==1) continue;
            if (sscanf(line,"MemAvailable: %ld",&avail)==1) break;
        }
        fclose(f);
        if (total>0 && avail>=0 && avail<=total) s->memory=1.0-(double)avail/total;
    }
    struct statvfs fs;
    if (!statvfs("/",&fs) && fs.f_blocks) {
        s->storage=(double)fs.f_bavail/fs.f_blocks;
        s->disk_free=(double)fs.f_bavail*fs.f_frsize/(1ULL<<30);
    }
}

static void meter(int x,double v,uint32_t accent) {
    pill(x,782,226,8,0x25344a);
    if (v>0) pill(x,782,(int)fmax(8,round(v*226)),8,accent);
}

static void certificate(const char *hex) {
    char line[33];
    draw(34,863,BODY,MUTED,"Certificate SHA-256");
    for (int i=0;i<2;i++) {
        snprintf(line,sizeof(line),"%.32s",hex+i*32);
        fitted(34,896+i*28,472,line);
    }
}

static int64_t now_ms(void);

static void battery_warning(const struct status *s) {
    char msg[80];
    const char *title=NULL,*detail=NULL;
    if (s->deadline) {
        title=!strcmp(s->alarm,"heat")?"Battery too hot":"Critical battery";
        long left=s->deadline-(long)(now_ms()/1000);
        snprintf(msg,sizeof(msg),"Automatic shutdown in %ld s",left>0?left:0);
        detail=left>0?msg:"Shutting down...";
    } else if (!strcmp(s->alarm,"warm")) {
        title="Battery temperature high";
        detail="Disconnect power and let the phone cool";
    } else if (!strcmp(s->alarm,"low")) {
        title="Low battery";
        detail="Connect a charger";
    } else if (!strcmp(s->alarm,"sensor")) {
        title="Battery reading unavailable";
        detail="Check the battery monitor";
    }
    if (!title) return;
    pill(22,254,496,102,0x251e29);
    draw((W-width(MID,title))/2,296,MID,AMBER,title);
    centered(330,BODY,detail);
}

static void compose(const struct status *s,time_t now) {
    memcpy(screen,bg,sizeof(screen));
    char buf[128];
    bool online=s->address[0] && s->ssh;
    const char *tag=online?"SSH online":!s->wifi?"Offline":!*s->address?"Getting IP":"SSH offline";
    if (*s->code) tag="First login";
    if (*s->stage) { tag="Wi-Fi setup"; online=false; }
    int tw=width(BODY,tag)+54;
    fitted(80,53,416-tw,s->host);
    battery_warning(s);
    pill(506-tw,23,tw,44,online?0x123a43:0x473641);
    pill(524-tw,40,10,10,online?MINT:AMBER);
    draw(544-tw,52,BODY,online?MINT:AMBER,tag);
    struct tm local;
    localtime_r(&now,&local);
    strftime(buf,sizeof(buf),"%H:%M",&local);
    centered(176,CLOCK_FONT,buf);
    strftime(buf,sizeof(buf),"%A, %B %-d",&local);
    centered(217,DATE_FONT,buf);
    if (*s->stage) {
        for (int y=416;y<H;y++) for (int i=0;i<W;i++) screen[y][i]=0xff0a1322;
        if (!strcmp(s->stage,"joining") || !strcmp(s->stage,"retry")) {
            centered(550,MID,!strcmp(s->stage,"joining")?"Connecting to Wi-Fi...":"Starting hotspot...");
            centered(609,BODY,"Watch this screen for the next step.");
            return;
        }
        draw(34,461,MID,MINT,"Join this setup hotspot");
        if (!strcmp(s->stage,"failed")) draw(34,500,BODY,AMBER,"Connection failed. Rejoin and try again.");
        else draw(34,500,BODY,MUTED,"Use a second phone or computer.");
        draw(34,557,BODY,MUTED,"Hotspot name");
        draw(34,599,BIG,WHITE,s->hotspot);
        draw(34,658,BODY,MUTED,"Hotspot password");
        draw(34,699,BIG,WHITE,s->key);
        draw(34,757,BODY,MUTED,"Then open this address");
        draw(34,802,BIG,MINT,"https://10.42.0.1");
        certificate(s->apcert);
        return;
    }
    fitted(34,504,224,*s->ssid?s->ssid:s->wifi?"Connected":"Disconnected");
    fitted(280,504,226,*s->address?s->address:"--");
    if (*s->code) {
        for (int y=540;y<H;y++) for (int i=0;i<W;i++) screen[y][i]=0xff0a1322;
        draw(34,583,DATE_FONT,MINT,"Set up your web terminal");
        if (*s->address && *s->fingerprint) {
            snprintf(buf,sizeof(buf),"https://%s/",s->address);
            draw(34,628,MID,WHITE,buf);
            draw(34,677,BODY,MUTED,"Username");
            draw(280,677,BODY,MUTED,"Password");
            draw(34,711,DATE_FONT,WHITE,"operator");
            draw(280,711,DATE_FONT,WHITE,"a2core-setup");
            draw(34,767,BODY,MUTED,"One-time phone code");
            draw(34,810,BIG,MINT,s->code);
            certificate(s->fingerprint);
        } else {
            draw(34,640,BODY,WHITE,"Waiting for Wi-Fi and HTTPS.");
            draw(34,690,BODY,MUTED,"The setup hotspot will start if needed.");
        }
        return;
    }
    if (s->capacity>0 && s->capacity<=100)
        for (int i=0;i<(s->capacity*16+50)/100;i++)
            for (int j=0;j<8;j++) pixel(38+i,574+j,s->capacity<15?AMBER:MINT,255);
    if (s->capacity==UNKNOWN) strcpy(buf,"--");
    else snprintf(buf,sizeof(buf),"%ld%%",s->capacity);
    int x=34+draw(34,633,BIG,WHITE,buf)+12;
    // This kernel exposes the raw S2MU005 sign. Negative means net charging.
    if (s->paused && s->current>=-20000) {
        draw(x,631,TAG,MINT,"Paused");
    } else if (s->current!=UNKNOWN) {
        const char *flow=s->current < -20000?"Charging":s->current > 20000?"Discharging":"Idle";
        draw(x,631,TAG,s->current < -20000?MINT:MUTED,flow);
    }
    if (s->temp==UNKNOWN) strcpy(buf,"--");
    else snprintf(buf,sizeof(buf),"%.1f °C",s->temp/10.);
    draw(280,633,BIG,WHITE,buf);
    if (s->memory>=0) snprintf(buf,sizeof(buf),"%.0f%%",100*s->memory);
    else strcpy(buf,"--");
    x=34+draw(34,764,BIG,WHITE,buf);
    if (s->memory>=0) draw(x+9,763,BODY,MUTED,"used");
    if (s->storage>=0) snprintf(buf,sizeof(buf),"%.1f",s->disk_free);
    else strcpy(buf,"--");
    x=280+draw(280,764,BIG,WHITE,buf);
    if (s->storage>=0) draw(x+9,763,BODY,MUTED,"GiB free");
    meter(34,s->memory,MINT);
    meter(280,s->storage,0x97a9ff);
    if (s->uptime < 0) strcpy(buf,"--");
    else if (s->uptime < 60) strcpy(buf,"< 1 min");
    else if (s->uptime < 3600) snprintf(buf,sizeof(buf),"%ld min",s->uptime/60);
    else if (s->uptime < 86400) snprintf(buf,sizeof(buf),"%ld h %ld min",s->uptime/3600,s->uptime/60%60);
    else snprintf(buf,sizeof(buf),"%ld d %ld h",s->uptime/86400,s->uptime/3600%24);
    right(871,DATE_FONT,WHITE,buf);
    right(924,BODY,MUTED,s->kernel);
}

static int set_mode(int mode) {
    int fd=open("/dev/tty1",O_RDWR|O_NOCTTY);
    if (fd<0 || ioctl(fd,KDSETMODE,mode)<0) {
        perror("tty1 KDSETMODE");
        return 1;
    }
    close(fd);
    return 0;
}

enum { REFRESH_MS=5000, DIM_REFRESH_MS=15000 };

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (int64_t)t.tv_sec*1000+t.tv_nsec/1000000;
}

// Open only the onboard devices. Event numbers can change across boots.
enum { TOUCH, BUTTONS, INPUT_COUNT };
static int open_input(int kind) {
    const char *name=kind==TOUCH ? "Synaptics TD4101" : "GPIO Keys";
    glob_t paths={0};
    int fd=-1;
    if (!glob("/dev/input/event*",0,NULL,&paths)) {
        for (size_t i=0;i<paths.gl_pathc;i++) {
            char actual[64]={0},phys[64]={0};
            int clock=CLOCK_MONOTONIC;
            fd=open(paths.gl_pathv[i],O_RDONLY|O_NONBLOCK|O_CLOEXEC);
            if (fd<0) continue;
            if (ioctl(fd,EVIOCGNAME(sizeof(actual)),actual)>0 && !strcmp(actual,name) &&
                (kind==TOUCH || (ioctl(fd,EVIOCGPHYS(sizeof(phys)),phys)>0 &&
                 !strcmp(phys,"gpio-keys/input0") && !ioctl(fd,EVIOCSCLOCKID,&clock)))) break;
            close(fd);
            fd=-1;
        }
    }
    globfree(&paths);
    return fd;
}

static int key_down(int fd,unsigned code) {
    unsigned char keys[KEY_MAX/8+1]={0};
    if (ioctl(fd,EVIOCGKEY(sizeof(keys)),keys)<0) return -1;
    return !!(keys[code/8] & (1u<<(code%8)));
}

#define SAVED_LEVEL "/var/lib/a2core-screen/brightness"
static void save_level(int level) {
    FILE *f=fopen(SAVED_LEVEL ".tmp","w");
    if (!f) return;
    int n=fprintf(f,"%d\n",level);
    if (!fclose(f) && n>0) rename(SAVED_LEVEL ".tmp",SAVED_LEVEL);
}

static bool read_events(int fd,int kind,struct controls *c) {
    struct input_event events[64];
    ssize_t n=read(fd,events,sizeof(events));
    if (n<0 && (errno==EAGAIN || errno==EINTR)) return true;
    if (n<=0) return false;
    if (kind==TOUCH) {
        int down=key_down(fd,BTN_TOUCH);
        if (down<0) return false;
        c->held=down;
        wake(c,now_ms());
        return true;
    }
    int before=c->level;
    for (size_t i=0;i<(size_t)n/sizeof(*events);i++) {
        struct input_event *e=&events[i];
        // Discard an incomplete gesture and reopen after evdev overflow.
        if (e->type==EV_SYN && e->code==SYN_DROPPED) return false;
        if (e->type==EV_KEY)
            button(c,e->code,e->value,(int64_t)e->input_event_sec*1000+e->input_event_usec/1000);
    }
    if (before!=c->level) save_level(c->level);
    return true;
}

#define BRIGHTNESS "/sys/class/backlight/a2core/brightness"
static bool set_backlight(int level) {
    char value[16];
    int len=snprintf(value,sizeof(value),"%d\n",level);
    int fd=open(BRIGHTNESS,O_WRONLY|O_CLOEXEC);
    if (fd<0) return false;
    ssize_t n=write(fd,value,len);
    close(fd);
    return n==len;
}

static void power_message(int64_t elapsed) {
    for (int y=0;y<H;y++) for (int x=0;x<W;x++) screen[y][x]=0xff0a1322;
    if (elapsed>=HOLD_MS) {
        centered(485,BIG,"Shutting down...");
        centered(533,BODY,"You can release Power now.");
        return;
    }
    char msg[64];
    snprintf(msg,sizeof(msg),"Shut down in %ld s",(long)((HOLD_MS-elapsed+999)/1000));
    centered(440,BIG,msg);
    pill(90,476,360,10,0x25344a);
    pill(90,476,360*elapsed/HOLD_MS,10,AMBER);
    centered(541,BODY,"Release Power to cancel");
}

static void brightness_message(int level) {
    char msg[48];
    snprintf(msg,sizeof(msg),"Brightness   %d%%",(100*level+MAX_LEVEL/2)/MAX_LEVEL);
    pill(77,117,386,86,0x0a1322);
    centered(156,DATE_FONT,msg);
    pill(132,174,276,7,0x25344a);
    pill(132,174,276*level/MAX_LEVEL,7,MINT);
}

static void dim_pixels(void) {
    // Quarter each RGB channel independently, preserving the alpha byte.
    for (int y=0;y<H;y++) for (int x=0;x<W;x++) {
        uint32_t c=screen[y][x];
        screen[y][x]=(c&0xff000000u) | ((c>>2)&0x003f3f3fu);
    }
}

static int run(void) {
    int fd=open("/dev/fb0",O_RDWR|O_CLOEXEC);
    struct fb_fix_screeninfo f;
    struct fb_var_screeninfo v;
    if (fd<0 || ioctl(fd,FBIOGET_FSCREENINFO,&f)<0 || ioctl(fd,FBIOGET_VSCREENINFO,&v)<0) {
        perror("fb0");
        return 1;
    }
    if (v.xres!=W || v.yres!=H || v.xoffset || v.yoffset || v.bits_per_pixel!=32 ||
        f.line_length!=W*4 || v.red.offset!=16 || v.green.offset!=8 || v.blue.offset!=0) {
        fprintf(stderr,"Unsupported framebuffer %ux%u, %u bpp, stride %u, RGB offsets %u/%u/%u\n",
                v.xres,v.yres,v.bits_per_pixel,f.line_length,v.red.offset,v.green.offset,v.blue.offset);
        return 1;
    }
    init_art();
    struct status s={0};
    struct utsname os;
    if (!uname(&os)) {
        snprintf(s.kernel,sizeof(s.kernel),"%s",os.release);
        snprintf(s.host,sizeof(s.host),"%s%s",os.nodename,
                 !strncmp(os.nodename,"a2core-",7)?".local":"");
    }
    struct pollfd input[INPUT_COUNT]={{.fd=-1,.events=POLLIN},{.fd=-1,.events=POLLIN}};
    long saved=number(SAVED_LEVEL);
    struct controls c={.level=saved>=MIN_LEVEL && saved<=MAX_LEVEL ? (int)saved : NORMAL_LEVEL};
    wake(&c,now_ms());
    int64_t refresh=0,retry=0,check_alarm=0;
    int previous_level=-1;
    bool hardware=false;
    for (;;) {
        int64_t now=now_ms();
        if (now>=check_alarm) {
            char alarm[16]="";
            long deadline=0;
            FILE *f=fopen("/run/a2core-battery/status","r");
            if (f) {
                if (fscanf(f,"%15s %ld",alarm,&deadline)!=2) alarm[0]=0;
                fclose(f);
            }
            if (strcmp(alarm,s.alarm)) {
                if (deadline || !strcmp(alarm,"warm")) wake(&c,now);
                strcpy(s.alarm,alarm);
                refresh=0;
            }
            s.deadline=deadline;
            check_alarm=now+REFRESH_MS;
        }
        if (now>=retry) {
            for (int i=0;i<INPUT_COUNT;i++) if (input[i].fd<0) {
                input[i].fd=open_input(i);
                if (input[i].fd>=0) fprintf(stderr,"%s ready\n",i==TOUCH?"Touchscreen":"GPIO buttons");
            }
            retry=now+REFRESH_MS;
        }
        if (!c.power_down && !c.off && now>=refresh) {
            struct status old=s;
            read_status(&s);
            now=now_ms();
            if (strcmp(s.stage,old.stage) || strcmp(s.code,old.code) ||
                strcmp(s.hotspot,old.hotspot) || (!*old.address && *s.address))
                wake(&c,now);
            refresh=now+(now>=c.idle_at && !*s.stage && !*s.code ? DIM_REFRESH_MS : REFRESH_MS);
        }
        if (input[TOUCH].fd<0) c.idle_at=now+IDLE_MS;
        bool shutdown=false;
        if (c.power_down && now-c.pressed_at>=HOLD_MS) {
            // A queued key-down alone must never shut the server off.
            shutdown=shutdown_due(&c,now,key_down(input[BUTTONS].fd,KEY_POWER)==1);
            if (!shutdown) {
                c.power_down=false;
                wake(&c,now);
            }
        }
        int level=light_level(&c,now);
        if (level!=previous_level || !hardware) {
            hardware=set_backlight(level);
            if (previous_level<0)
                fprintf(stderr,"Idle dimming: %s\n",hardware?"TD4101 backlight":"framebuffer fallback");
            previous_level=level;
        }
        if (countdown(&c,now)) power_message(now-c.pressed_at);
        else if (!level) memset(screen,0,sizeof(screen));
        else {
            compose(&s,time(NULL));
            if (now<c.feedback_until) brightness_message(c.level);
            if (level==DIM_LEVEL && !hardware) dim_pixels();
        }
        if (memcmp(previous,screen,sizeof(screen))) {
            size_t pos=0;
            while (pos<sizeof(screen)) {
                ssize_t n=pwrite(fd,(const char*)screen+pos,sizeof(screen)-pos,pos);
                if (n<0 && errno==EINTR) continue;
                if (n<=0) {
                    perror("write fb0");
                    return 1;
                }
                pos+=n;
            }
            memcpy(previous,screen,sizeof(screen));
        }
        if (shutdown) {
            fprintf(stderr,"Power held for three seconds, requesting shutdown\n");
            sleep(1);
            return SHUTDOWN_EXIT;
        }
        int64_t next=check_alarm;
        if (s.deadline && !c.off && next>now+1000) next=now+1000;
        if (!c.off && !c.power_down && refresh<next) next=refresh;
        if ((input[TOUCH].fd<0 || input[BUTTONS].fd<0) && retry<next) next=retry;
        if (!c.off && !c.held && c.idle_at>now && c.idle_at<next) next=c.idle_at;
        if (c.feedback_until>now && c.feedback_until<next) next=c.feedback_until;
        if (c.power_down) {
            int64_t tick=c.pressed_at+COUNTDOWN_MS;
            if (tick<=now) tick=now+100;
            if (tick>c.pressed_at+HOLD_MS) tick=c.pressed_at+HOLD_MS;
            if (tick<next) next=tick;
        }
        for (;;) {
            int64_t wait=next-now_ms();
            int ready=poll(input,INPUT_COUNT,wait>0?(int)wait:0);
            if (ready<0 && errno==EINTR) continue;
            if (ready<0) { perror("poll"); return 1; }
            if (!ready) break;
            bool redraw=false;
            for (int i=0;i<INPUT_COUNT;i++) if (input[i].revents) {
                if (input[i].revents!=POLLIN || !read_events(input[i].fd,i,&c)) {
                    close(input[i].fd);
                    input[i].fd=-1;
                    if (i==BUTTONS) c.power_down=false;
                    else c.held=false;
                    wake(&c,now_ms());
                    retry=now_ms()+REFRESH_MS;
                    redraw=true;
                }
                if (i==BUTTONS || level<=DIM_LEVEL) redraw=true;
            }
            if (redraw) break;
        }
    }
}

// This runs only as the service manager's fixed post-stop command. The
// dashboard itself stays unprivileged and cannot pass arbitrary commands.
static int finish(void) {
    const char *code=getenv("EXIT_CODE"), *status=getenv("EXIT_STATUS");
    const char *result=getenv("SERVICE_RESULT");
    if (result && !strcmp(result,"success") && code && !strcmp(code,"exited") &&
        status && !strcmp(status,"42")) {
        execl("/usr/bin/systemctl","systemctl","--no-block","poweroff",(char *)NULL);
        perror("systemctl poweroff");
    }
    set_backlight(NORMAL_LEVEL);
    return set_mode(KD_TEXT);
}

int main(int argc,char **argv) {
    if (argc==1) return run();
    if (!strcmp(argv[1],"--graphics")) return set_mode(KD_GRAPHICS);
    if (!strcmp(argv[1],"--finish")) return finish();
    if (!strcmp(argv[1],"--console")) {
        set_backlight(NORMAL_LEVEL);
        return set_mode(KD_TEXT);
    }
#ifdef PREVIEW
    init_art();
    struct status s={.host="a2core-0123abcd.local",.ssid="Home",.address="192.0.2.24",.kernel="6.18.71-a2core-server",
        .capacity=99,.current=-180000,.temp=270,.uptime=7380,.ssh=true,.wifi=true,
        .memory=.21,.storage=.91,.disk_free=4.9};
    if (!strcmp(argv[1],"--offline")) {
        s.wifi=s.ssh=false;
        s.ssid[0]=s.address[0]=0;
        s.current=240000;
        s.capacity=100;
        s.temp=UNKNOWN;
    }
    if (!strcmp(argv[1],"--setup")) {
        strcpy(s.code,"0123456789ab");
        strcpy(s.ssid,"Home");
        strcpy(s.address,"192.0.2.24");
        strcpy(s.fingerprint,"0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF");
    }
    if (!strcmp(argv[1],"--hotspot")) {
        strcpy(s.stage,"setup");
        strcpy(s.hotspot,"A2-Core-ABCD");
        strcpy(s.key,"0123456789abcdef");
        strcpy(s.apcert,"0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF");
    }
    if (!strcmp(argv[1],"--paused")) {
        s.capacity=80;
        s.current=120000;
        s.paused=true;
    }
    if (!strcmp(argv[1],"--warm")) {
        strcpy(s.alarm,"warm");
        s.temp=410;
    }
    compose(&s,1798346416);
    return fwrite(screen,1,sizeof(screen),stdout)!=sizeof(screen);
#else
    return 2;
#endif
}
