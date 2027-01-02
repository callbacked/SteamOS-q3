// q3pass: the pictures of two of the headset's cameras, for passthrough. It asks Meta's sensors service for a camera stream, as Meta's
// tracker does, and copies each new pair of pictures into a file that programs outside the island read.
// Runs in the Android root of island-inner.sh:
//   q3pass [seconds, 0 = until stopped] [purpose] [camera system] [file] [smaller: 1, 2 or 4] [every nth pair]
//   colour: q3pass 0 passthrough color        grey, the two front tracking cameras: q3pass 0 mr_monochrome worldTracking
// The file: 4096 bytes of header, then SLOTS places of the same size; pair number n (from 1) is in place (n - 1) % SLOTS.
//   +0 u32 pairs written so far   +4 'Q3P2'   +8 u32 cameras   +12 u32 places   +16 u32 bytes in a place   +20 u32 smaller   +24 u32 4096
//   +64 + 64 * k, for camera k: u32 camera, width, height, bytes in a row (of the stored picture), format (1 grey, 14 colour: a plane
//   of brightness, then a plane with one pair of colour bytes for each 2 x 2 points, or for each point when smaller is 2),
//   where the brightness plane starts in a place, where the colour plane starts (0: none), bytes in a colour row, colour width,
//   colour height, colour order (0: blue difference first, 1: red difference first), the camera's own width, height
// A place: +0 u32 number of the pair it holds (0 while it is written)   +8 u64 the service's number of the pair
//   +64 + 32 * k: i64 time of the picture (ns, the clock that does not stop), f64 exposure (s), f64 gain, u32 1 = picture there
// A reader takes the count, reads that place, and checks that the place still says the same number.
typedef unsigned long size_t; typedef unsigned long u64; typedef long i64; typedef unsigned u32; typedef unsigned char u8; typedef unsigned short u16;
void *dlopen(const char *, int); void *dlsym(void *, const char *); char *dlerror(void);
int dprintf(int, const char *, ...); int open(const char *, int, ...); int close(int); int usleep(unsigned); void exit(int); void _exit(int);
void *memcpy(void *, const void *, size_t); void *memset(void *, int, size_t); size_t strlen(const char *);
void *mmap(void *, size_t, int, int, int, long); int ftruncate(int, long); int unlink(const char *); void *signal(int, void (*)(int));
struct timespec { long s, ns; }; int clock_gettime(int, struct timespec *);

struct ptr { void *p; long more[3]; };          // C++ returns a smart pointer through memory, as C does with a struct of this size
struct text { char size, s[23]; };              // libc++'s std::string with up to 22 characters
struct maybe { struct text t; long is_there; }; // std::optional<std::string>
struct limit { long ns; int kind; };            // std::variant<duration, time_point>, 0 = duration
struct call { char room[32]; void *f; };        // std::function; f points at an object that starts with its function table
struct span { size_t n; void *p; };
struct meta { u8 *begin, *end, *cap; u32 x, pad; };   // the stream's buffers: a vector of entries, one for each camera
struct planes { u32 count, pad; struct { u8 *data; u32 step, row; } p[4]; };   // AHardwareBuffer_Planes
static struct text text(const char *s) { struct text t = { (char)(strlen(s) * 2) }; for (int i = 0; s[i] && i < 22; i++) t.s[i] = s[i]; return t; }
#define U32(p) (*(u32 *)(p))
#define SLOTS 3

static int (*lock)(void *, u64, int, void *, void **), (*unlock)(void *, int *), (*lockplanes)(void *, u64, int, void *, struct planes *);
static struct meta M;
static u8 *out; static u32 place, smaller = 1, every = 1;
static struct cam { u32 id, type, sw, sh, w, h, row, format, at, cat, crow, cw, ch, told; } cams[2]; static int ncam;
static long sets, stored, failed, shown; static double spent;
static volatile int done;
static double now(void) { struct timespec t; clock_gettime(1, &t); return t.s + t.ns * 1e-9; }
static void leave(int s) { (void)s; done = 1; }

static u8 *buffer(u32 camera, u32 type, u32 index)   // the entry of this camera, then its buffer of this number
{
	for (u8 *e = M.begin; e + 0x38 <= M.end; e += 0x38) if (U32(e) == camera && U32(e + 4) == type) {
		u8 *b = *(u8 **)(e + 8), *end = *(u8 **)(e + 16);
		return b + (u64)index * 0x68 + 0x68 <= end ? b + (u64)index * 0x68 : 0;
	}
	return 0;
}
// one plane: as it is, or each s x s points (of n bytes each) as their mean
static void plane(u8 *to, u32 torow, const u8 *from, u32 fromrow, u32 w, u32 h, u32 s, u32 n)
{
	for (u32 r = 0; r < h; r++) {
		const u8 *a = from + (u64)(r * s) * fromrow, *b = a + fromrow; u8 *d = to + (u64)r * torow;
		if (s == 1) memcpy(d, a, (size_t)w * n);
		else if (s == 2 && n == 1) for (u32 x = 0; x < w; x++) d[x] = (u8)((a[2 * x] + a[2 * x + 1] + b[2 * x] + b[2 * x + 1] + 2) >> 2);
		else if (s == 2) for (u32 x = 0; x < 2 * w; x++) d[x] = (u8)((a[2 * x - (x & 1)] + a[2 * x - (x & 1) + 2] + b[2 * x - (x & 1)] + b[2 * x - (x & 1) + 2] + 2) >> 2);
		else { const u8 *c = b + fromrow, *e = c + fromrow;   // 4 x 4, brightness only
			for (u32 x = 0; x < w; x++) { u32 v = 8; for (u32 i = 0; i < 4; i++) v += a[4 * x + i] + b[4 * x + i] + c[4 * x + i] + e[4 * x + i]; d[x] = (u8)(v >> 4); } }
	}
}
static void nothing(void *f) { (void)f; }
static void picture(void *f, struct span *o)          // the service gets the buffers back as soon as this returns
{
	(void)f;
	u8 *set = o->p;
	if (o->n == 1 && (u64)o->p > 0x10000000) { struct span *in = o->p; if (in->n == 1 && (u64)in->p > 0x10000000) set = in->p; }   // a list in a list, with one set
	sets++;
	int n = set[0x419]; if (n > 10) n = 10;
	if (shown < 2) {
		shown++; dprintf(1, "q3pass: set %lu with %d pictures\n", *(u64 *)set, n);
		for (int i = 0; i < n; i++) { u8 *r = set + 8 + i * 0x68; dprintf(1, "q3pass:   camera %u buffer %u type %u kind %u slot %u tag %u exposure %.6f gain %.3f time %ld, other time %+ld ns, now %+.3f ms\n",
			U32(r), U32(r + 4), U32(r + 8), U32(r + 12), r[0x13], U32(r + 0x14), *(double *)(r + 0x18), *(double *)(r + 0x20), *(i64 *)(r + 0x48), *(i64 *)(r + 0x40) - *(i64 *)(r + 0x48), now() * 1e3 - *(i64 *)(r + 0x48) / 1e6); }
	}
	if (!out || sets % every) return;
	double t0 = now();
	volatile u32 *count = (volatile u32 *)out; u32 number = *count + 1;
	u8 *p = out + 4096 + (u64)((number - 1) % SLOTS) * place;
	U32(p) = 0; __atomic_thread_fence(5);
	*(u64 *)(p + 8) = *(u64 *)set; for (int k = 0; k < ncam; k++) U32(p + 64 + 32 * k + 24) = 0;
	int got = 0;
	for (int i = 0; i < n; i++) {
		u8 *r = set + 8 + i * 0x68;
		if (U32(r + 12) <= 1) continue;               // not received, or not whole
		struct cam *c = 0; int k = 0; for (; k < ncam; k++) if (cams[k].id == U32(r) && cams[k].type == U32(r + 8)) { c = &cams[k]; break; }
		u8 *b = c ? buffer(c->id, c->type, U32(r + 4)) : 0;
		if (!b) continue;
		void *ahb = *(void **)(b + 0x58);
		if (c->cat) {
			struct planes q; memset(&q, 0, sizeof q);
			if (lockplanes(ahb, 3, -1, 0, &q) || q.count < 3 || q.p[1].step != 2) { failed++; if (q.count) unlock(ahb, 0); continue; }   // 3: read by the CPU, often
			u8 *uv = q.p[1].data < q.p[2].data ? q.p[1].data : q.p[2].data;
			if (!c->told) { c->told = 1; U32(out + 64 + 64 * k + 40) = uv == q.p[2].data;
				dprintf(1, "q3pass: camera %u: brightness rows of %u bytes, colour plane %ld bytes after the start, rows of %u bytes, %s first\n",
					c->id, q.p[0].row, (long)(uv - q.p[0].data), q.p[1].row, uv == q.p[2].data ? "red difference" : "blue difference"); }
			plane(p + c->at, c->row, q.p[0].data, q.p[0].row, c->w, c->h, smaller, 1);
			plane(p + c->cat, c->crow, uv, q.p[1].row, c->cw, c->ch, smaller == 4 ? 2 : 1, 2);
		} else {
			void *from = 0;
			if (lock(ahb, 3, -1, 0, &from) || !from) { failed++; continue; }
			plane(p + c->at, c->row, from, U32(b + 0x28), c->w, c->h, smaller, 1);
		}
		unlock(ahb, 0);
		u8 *h = p + 64 + 32 * k; *(i64 *)h = *(i64 *)(r + 0x48); *(double *)(h + 8) = *(double *)(r + 0x18); *(double *)(h + 16) = *(double *)(r + 0x20); U32(h + 24) = 1;
		got++;
	}
	if (!got) return;
	__atomic_thread_fence(5); U32(p) = number; __atomic_thread_fence(5); *count = number;
	stored++; spent += now() - t0;
}
static void *table[] = { nothing, nothing, nothing, nothing, nothing, nothing, picture }, *function[] = { table };

static void *sym(void *lib, const char *name)
{
	void *f = lib ? dlsym(lib, name) : 0;
	if (!f) { dprintf(1, "q3pass: %s: %s\n", name, dlerror()); exit(1); }
	return f;
}
static int number(const char *s) { int v = 0; while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0'); return v; }

__attribute__((used)) int q3main(int argc, char **argv)
{
	int seconds = argc > 1 ? number(argv[1]) : 10; const char *purpose = argc > 2 ? argv[2] : "passthrough", *system = argc > 3 ? argv[3] : "color";
	const char *file = argc > 4 ? argv[4] : "/q2/pass";
	if (argc > 5) smaller = number(argv[5]); if (argc > 6) every = number(argv[6]);
	if (strlen(purpose) > 22 || strlen(system) > 22 || (smaller != 1 && smaller != 2 && smaller != 4) || !every) {
		dprintf(1, "usage: q3pass [seconds] [purpose] [camera system] [file] [smaller: 1, 2 or 4] [every nth pair]\n"); return 2; }
	void *hidl = dlopen("libhidlbase.so", 2), *lib = dlopen("libvrsensors-hidlwrapper.so", 2), *window = dlopen("libnativewindow.so", 2);
	struct ptr (*self)(void) = sym(hidl, "_ZN7android8hardware12ProcessState4selfEv");
	void (*threads)(void *) = sym(hidl, "_ZN7android8hardware12ProcessState15startThreadPoolEv");
	struct ptr (*provider)(void) = sym(lib, "_ZN3OVR7Sensors11HidlWrapper2v120createCameraProviderEv");
	struct ptr (*compositor)(void) = sym(lib, "_ZN3OVR7Sensors11HidlWrapper2v122createStreamCompositorEv");
	lock = sym(window, "AHardwareBuffer_lock"); unlock = sym(window, "AHardwareBuffer_unlock"); lockplanes = sym(window, "AHardwareBuffer_lockPlanes");
	threads(self().p);                           // the service may call back
	void **cameras = provider().p;
	if (!cameras) { dprintf(1, "q3pass: the sensors service does not run\n"); return 1; }
	struct text sys = text(system), who = text("q3pass"); struct maybe what = { text(purpose), 1 };
	struct ptr (*get)(void *, struct text *, struct text *, struct maybe *) = ((void **)cameras[0])[14];   // CameraProvider::getStreamInternal
	void **stream = get(cameras, &sys, &who, &what).p;
	if (!stream) { dprintf(1, "q3pass: %s has no stream called %s\n", system, purpose); return 1; }
	M = ((struct meta (*)(void *))((void **)stream[0])[2])(stream);                                        // CameraStream::getMetadata
	long at = 4096;
	for (u8 *e = M.begin; e + 0x38 <= M.end; e += 0x38) {
		u8 *b = *(u8 **)(e + 8), *end = *(u8 **)(e + 16);
		dprintf(1, "q3pass: camera %u type %u: %ld buffers", U32(e), U32(e + 4), (long)(end - b) / 0x68);
		if (b + 0x68 > end) { dprintf(1, "\n"); continue; }
		dprintf(1, ", %u x %u, %u bytes in a row, format %u, use 0x%lx\n", U32(b + 8), U32(b + 0xc), U32(b + 0x28), *(u16 *)(b + 0x10), *(u64 *)(b + 0x18));
		u32 fmt = *(u16 *)(b + 0x10), grey = fmt == 1 || fmt == 12, colour = fmt == 3 || fmt == 14 || fmt == 15;
		if (ncam < 2 && (grey || colour) && U32(b + 0x28) >= U32(b + 8) && U32(b + 0x28) <= 8192 && U32(b + 0xc) <= 8192) {
			struct cam *c = &cams[ncam++];
			c->id = U32(e); c->type = U32(e + 4); c->sw = U32(b + 8); c->sh = U32(b + 0xc); c->format = grey ? 1 : 14;
			c->w = c->sw / smaller; c->h = c->sh / smaller; c->row = (c->w + 15) & ~15u; c->at = (u32)at;
			at += ((long)c->row * c->h + 4095) / 4096 * 4096;
			if (colour) {
				c->cw = c->sw / 2 / (smaller == 4 ? 2 : 1); c->ch = c->sh / 2 / (smaller == 4 ? 2 : 1); c->crow = (2 * c->cw + 15) & ~15u; c->cat = (u32)at;
				at += ((long)c->crow * c->ch + 4095) / 4096 * 4096;
			}
		}
	}
	if (ncam) {
		place = (u32)at; long all = 4096 + (long)SLOTS * place;
		unlink(file);                                // others may still read the old one: cutting it under them would end them
		int fd = open(file, 02 | 0100, 0644);        // O_RDWR | O_CREAT
		if (fd < 0 || ftruncate(fd, 0) || ftruncate(fd, all)) { dprintf(1, "q3pass: cannot make %s\n", file); return 1; }
		out = mmap(0, all, 3, 1, fd, 0); close(fd);
		if ((long)out < 0 && (long)out > -4096) { dprintf(1, "q3pass: cannot map %s\n", file); return 1; }
		U32(out + 4) = 0x32503351; U32(out + 8) = ncam; U32(out + 12) = SLOTS; U32(out + 16) = place; U32(out + 20) = smaller; U32(out + 24) = 4096;   // 'Q3P2'
		for (int k = 0; k < ncam; k++) { u32 *h = (u32 *)(out + 64 + 64 * k); struct cam *c = &cams[k];
			h[0] = c->id; h[1] = c->w; h[2] = c->h; h[3] = c->row; h[4] = c->format; h[5] = c->at; h[6] = c->cat; h[7] = c->crow; h[8] = c->cw; h[9] = c->ch; h[10] = 0; h[11] = c->sw; h[12] = c->sh; }
		dprintf(1, "q3pass: %s holds %d places of %u bytes, pictures %u x %u\n", file, SLOTS, place, cams[0].w, cams[0].h);
	} else dprintf(1, "q3pass: no pictures of a known kind in this stream: it is counted only\n");
	void (*start)(void *) = ((void **)stream[0])[5], (*stop)(void *) = ((void **)stream[0])[6];            // CameraStream::start, stop
	// The service only starts a stream for a client that also takes its pictures: stream -> handle -> composite.
	void **maker = compositor().p, **composite = ((struct ptr (*)(void *, struct text *))((void **)maker[0])[2])(maker, &who).p;   // createCompositeStream
	void **handle = ((void **(*)(void *))((void **)stream[0])[3])(stream);                                 // CameraStream::stream
	struct call each = { "", function };
	((void (*)(void *, struct call *))((void **)handle[0])[5])(handle, &each);                             // what to do with a picture
	((void (*)(void *, void *))((void **)handle[0])[2])(handle, composite);                                // addTo
	int (*wait)(void *, struct limit *) = ((void **)composite[0])[2];                                      // CompositeStream::wait
	signal(15, leave); signal(2, leave);
	start(stream);
	dprintf(1, "q3pass: %s runs\n", purpose);
	double t0 = now(), last = t0; long before = 0, sbefore = 0; int lines = 0;
	while (!done && (!seconds || now() - t0 < seconds)) {
		wait(composite, &(struct limit){ 100000000 });
		if (now() - last >= 5 && (lines < 3 || now() - last >= 60)) {      // three lines at the start, then one a minute
			dprintf(1, "q3pass: %ld sets, %.1f a second, %ld pairs stored (%.1f ms each), %ld pictures not readable\n", sets, (sets - before) / (now() - last),
				stored, stored > sbefore ? spent * 1000 / (stored - sbefore) : 0, failed);
			last = now(); before = sets; sbefore = stored; spent = 0; lines++;
		}
	}
	stop(stream);
	dprintf(1, "q3pass: %s stopped after %ld sets, %ld pairs stored, %ld pictures not readable\n", purpose, sets, stored, failed);
	_exit(0);                                    // the service cleans up after a client that is gone
	return 0;
}
__attribute__((naked, noreturn)) void _start(void) { __asm__ volatile("mov x29, #0\n" "mov x30, #0\n" "ldr x0, [sp]\n" "add x1, sp, #8\n" "bl q3main\n" "bl exit\n"); }
