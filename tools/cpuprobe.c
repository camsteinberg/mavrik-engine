/* cpuprobe: a 64-bit Windows program that checks what a processor does where Rosetta differs, run by the cpu gate
 * (patches 0071 and 0072). It opens no window.
 *
 *   cpuprobe.exe plain      without MAVRIK_X86_CPU: CLWB, RDPID and breakpoints as Rosetta has them
 *   cpuprobe.exe x86        with MAVRIK_X86_CPU=1: all of them work, and a program started by a program this one
 *                           starts sees the processor flags too
 *   cpuprobe.exe contexts   reads, clears and restores contexts with no breakpoint, which must log nothing
 *   cpuprobe.exe leaf N     prints leaf 7 after starting itself N times over, each copy from the one before
 *   cpuprobe.exe time N     the cost of N access violations a handler steps over, and of N first writes to
 *                           write-watched pages (no checks)
 *
 * Checks, each through a vectored handler:
 *   leaf7, clwb, rdpid     as the mode says; plain skips them where Rosetta has the flags itself
 * plain only:
 *   break-off              a breakpoint is accepted, stops nothing, costs nothing, and reads back as nothing
 * x86 only:
 *   break-self             a breakpoint armed from a handler's context fires each time it is reached, before the
 *                          instruction, with its bit in Dr6, until it is cleared, and reads back while it is armed
 *   break-fault            armed on the instruction that just faulted, it fires before that instruction runs again
 *   break-flags            code in the breakpoint's page sees no trap flag that isn't its own: not in PUSHF, not in the
 *                          context of a fault, and its own trap flag (by POPF or IRET) and INT3 raise their exceptions
 *   break-border           it fires in a page that is entered by an instruction which starts on the page before
 *   break-pass             a thread without the breakpoint runs through its page undisturbed; the owner still stops
 *   break-churn            two threads arm and disarm it over and over while two others run through the page
 *   break-read             it stays while another thread suspends its owner and reads its context over and over
 *   break-protect          another thread makes the page writable and executable again while the breakpoint is armed
 *   break-exit             threads that end or are killed with a breakpoint armed leave nothing behind
 *   break-kill             threads killed while they run through the page don't stop the others
 * both:
 *   bad-address            a non-canonical address is reported as a read with no address (-1)
 *   rewritten-cpuid        a CPUID that the instruction before it decrypts runs, 1000 times (two layouts)
 *   access, guard, watch   ordinary access violations, a guard page, and write watches (beside a breakpoint) are right
 *
 * Lines: "check\tNAME\tok|FAIL\tDETAIL", then "done\tFAILURES". Exit status: the number of failures. */
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TRAP_FLAG   0x100
#define RESUME_FLAG 0x10000
#define ARM_CODE    0xe0000001  /* raised for the handler to arm the breakpoint in "arm_at" */

static int failures;
static volatile DWORD checked;  /* when the last check ended */

static void check(const char *name, int ok, const char *fmt, ...)
{
    char detail[512];
    va_list args;
    va_start(args, fmt);
    vsnprintf(detail, sizeof(detail), fmt, args);
    va_end(args);
    checked = GetTickCount();
    printf("check\t%s\t%s\t%s\n", name, ok ? "ok" : "FAIL", detail);
    fflush(stdout);
    if (!ok) failures++;
}

/* ends the program when a check hangs */
static DWORD WINAPI watchdog(void *arg)
{
    while (GetTickCount() - checked < 90000) Sleep(1000);
    printf("check\thang\tFAIL\tthe check after the last one above did not end\n");
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), 99);
    return 0;
}

/* ---------------------------------------------------------------- code the checks run */

/* One page. CODE's work(x, &out) returns its own flags and sets out to (x + 1) * 2, with the breakpoint on the NOP. */
enum { WORK = 0x100, STOP = 0x107, INT3 = 0x200, READ = 0x220, WRITE = 0x230, OWN_TRAP = 0x240, OWN_TRAP_AT = 0x24a,
       CLWB = 0x260, RDPID = 0x270, IRET = 0x280, IRET_TRAP_AT = 0x29d };
static const BYTE work_code[] = {0x9c, 0x58, 0x50, 0x9d,     /* pushfq; pop rax; push rax; popfq */
                                 0x83, 0xc1, 0x01,           /* add ecx,1 */
                                 0x90,                       /* nop */
                                 0x01, 0xc9, 0x89, 0x0a, 0xc3};          /* add ecx,ecx; mov [rdx],ecx; ret */
static const BYTE int3_code[] = {0xcc, 0xc3};
static const BYTE read_code[] = {0x8b, 0x01, 0xc3};          /* mov eax,[rcx]; ret */
static const BYTE write_code[] = {0x89, 0x01, 0xc3};         /* mov [rcx],eax; ret */
static const BYTE own_trap_code[] = {0x9c, 0x58, 0x0d, 0x00, 0x01, 0x00, 0x00, 0x50, 0x9d,   /* set the trap flag */
                                     0x90, 0x90, 0xc3};      /* traps after the first nop, at the second */
static const BYTE iret_code[] = {0x48, 0x89, 0xe0, 0x8c, 0xd1, 0x51, 0x50, 0x9c,             /* push ss, rsp and flags, */
                                 0x81, 0x0c, 0x24, 0x00, 0x01, 0x00, 0x00, 0x8c, 0xc9, 0x51, /* the trap flag set, cs, */
                                 0x48, 0x8d, 0x0d, 0x03, 0x00, 0x00, 0x00, 0x51,             /* and the first nop; */
                                 0x48, 0xcf, 0x90, 0x90, 0x90, 0xc3};                        /* iretq */
static const BYTE clwb_code[] = {0x66, 0x0f, 0xae, 0x31, 0xb8, 0x01, 0x00, 0x00, 0x00, 0xc3};  /* clwb [rcx]; eax=1 */
static const BYTE rdpid_code[] = {0xf3, 0x0f, 0xc7, 0xf8, 0xc3};                             /* rdpid rax; ret */

typedef uint64_t (*work_fn)(int x, int *out);
typedef int (*ptr_fn)(void *ptr);

static BYTE *page;

static BYTE *make_page(void)
{
    BYTE *p = VirtualAlloc(NULL, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memset(p, 0xcc, 0x1000);
    memcpy(p + WORK, work_code, sizeof(work_code));
    memcpy(p + INT3, int3_code, sizeof(int3_code));
    memcpy(p + READ, read_code, sizeof(read_code));
    memcpy(p + WRITE, write_code, sizeof(write_code));
    memcpy(p + OWN_TRAP, own_trap_code, sizeof(own_trap_code));
    memcpy(p + IRET, iret_code, sizeof(iret_code));
    memcpy(p + CLWB, clwb_code, sizeof(clwb_code));
    memcpy(p + RDPID, rdpid_code, sizeof(rdpid_code));
    FlushInstructionCache(GetCurrentProcess(), p, 0x1000);
    return p;
}

/* ---------------------------------------------------------------- the handler */

struct seen
{
    DWORD     tid, code;
    ULONG_PTR addr, info0, info1;
    DWORD64   dr0, dr6, rcx;
    DWORD     flags;
};
static struct seen seen[4096];
static volatile LONG seen_count;
static volatile LONG quiet;             /* faults the timing loop steps over */
static ULONG_PTR arm_at;
static BYTE *fault_arms;                /* break-fault: arm on the fault at this address, then give it good_ptr */
static int good_value = 42;
static DWORD handler_tid;               /* the thread that recovers through "back" */
static CONTEXT back;
static volatile int recovered;

static LONG CALLBACK handler(EXCEPTION_POINTERS *ep)
{
    CONTEXT *c = ep->ContextRecord;
    EXCEPTION_RECORD *r = ep->ExceptionRecord;
    struct seen *s;
    LONG n;

    if (quiet && r->ExceptionCode == EXCEPTION_ACCESS_VIOLATION)
    {
        c->Rip += 2;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (r->ExceptionCode == ARM_CODE)
    {
        c->ContextFlags |= CONTEXT_DEBUG_REGISTERS;
        c->Dr0 = arm_at;
        c->Dr1 = c->Dr2 = c->Dr3 = c->Dr6 = 0;
        c->Dr7 = arm_at ? 1 : 0;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (r->ExceptionCode < 0x80000000) return EXCEPTION_CONTINUE_SEARCH;   /* debug strings and such */
    n = InterlockedIncrement(&seen_count) - 1;
    s = &seen[n % ARRAYSIZE(seen)];
    s->tid = GetCurrentThreadId();
    s->code = r->ExceptionCode;
    s->addr = (ULONG_PTR)r->ExceptionAddress;
    s->info0 = r->NumberParameters > 0 ? r->ExceptionInformation[0] : 0;
    s->info1 = r->NumberParameters > 1 ? r->ExceptionInformation[1] : 0;
    s->dr0 = c->Dr0;
    s->dr6 = c->Dr6;
    s->rcx = c->Rcx;
    s->flags = c->EFlags;

    if (r->ExceptionCode == EXCEPTION_SINGLE_STEP)
    {
        if (fault_arms && c->Rip == (ULONG_PTR)fault_arms)
        {
            c->Rcx = (ULONG_PTR)&good_value;
            c->Dr0 = c->Dr7 = 0;
            return EXCEPTION_CONTINUE_EXECUTION;
        }
        if (c->Dr7 & 0xff) c->EFlags |= RESUME_FLAG;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (r->ExceptionCode == EXCEPTION_BREAKPOINT)
    {
        c->Rip = (ULONG_PTR)r->ExceptionAddress + 1;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (r->ExceptionCode == STATUS_GUARD_PAGE_VIOLATION) return EXCEPTION_CONTINUE_EXECUTION;
    if (fault_arms && c->Rip == (ULONG_PTR)fault_arms && n < 10)
    {
        c->ContextFlags |= CONTEXT_DEBUG_REGISTERS;
        c->Dr0 = c->Rip;
        c->Dr7 = 1;
        c->EFlags &= ~RESUME_FLAG;
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (GetCurrentThreadId() != handler_tid) return EXCEPTION_CONTINUE_SEARCH;
    recovered = 1;
    back.Dr0 = back.Dr7 = 0;
    *c = back;
    return EXCEPTION_CONTINUE_EXECUTION;
}

/* Runs the statement; "recovered" is 1 after it when an exception the handler can't step over ended it. */
#define RUN(statement) do { \
        handler_tid = GetCurrentThreadId(); recovered = 0; \
        back.ContextFlags = CONTEXT_FULL; RtlCaptureContext(&back); \
        if (!recovered) { statement; } \
        handler_tid = 0; \
    } while (0)

static void clear_seen(void)
{
    memset(seen, 0, sizeof(seen));
    seen_count = 0;
}

static const char *first_seen(void)
{
    static char text[256];
    if (!seen_count) return "no exception";
    snprintf(text, sizeof(text), "%ld exception(s), first %08lx at %p (%llx, %llx), flags %lx, dr6 %llx", seen_count,
             seen[0].code, (void *)seen[0].addr, (unsigned long long)seen[0].info0, (unsigned long long)seen[0].info1,
             seen[0].flags, seen[0].dr6);
    return text;
}

static void arm(void *addr)
{
    arm_at = (ULONG_PTR)addr;
    RaiseException(ARM_CODE, 0, 0, NULL);
}

/* The exceptions so far are count stops of thread tid at the breakpoint, each before the instruction. */
static int stops(int count, DWORD tid, int x)
{
    int i;
    if (seen_count != count) return 0;
    for (i = 0; i < count; i++)
        if (seen[i].tid != tid || seen[i].code != EXCEPTION_SINGLE_STEP || seen[i].addr != (ULONG_PTR)page + STOP ||
            (seen[i].dr6 & 0xf) != 1 || (int)seen[i].rcx != x + 1 || (seen[i].flags & TRAP_FLAG))
            return 0;
    return 1;
}

/* ---------------------------------------------------------------- CPUID */

static void cpuid(int leaf, int sub, unsigned int r[4])
{
    __asm__ volatile("cpuid" : "=a"(r[0]), "=b"(r[1]), "=c"(r[2]), "=d"(r[3]) : "0"(leaf), "2"(sub));
}

static int start_copy(const char *args)
{
    STARTUPINFOA si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    char self[MAX_PATH], line[MAX_PATH + 64];
    DWORD code = 99;

    GetModuleFileNameA(NULL, self, sizeof(self));
    snprintf(line, sizeof(line), "\"%s\" %s", self, args);
    if (!CreateProcessA(self, line, NULL, NULL, TRUE, 0, NULL, NULL, &si, &pi)) return -1;
    WaitForSingleObject(pi.hProcess, 60000);
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return code;
}

static int has_leaf7_bits(void)
{
    unsigned int r[4];
    cpuid(7, 0, r);
    return (r[1] & 0x01800000) == 0x01800000 && (r[2] & 0x00400000);
}

static void check_flags(int want)
{
    unsigned int r[4];
    int data = 1234, ran = 0;
    uint64_t cpu = ~0ull;
    SYSTEM_INFO si;

    GetSystemInfo(&si);
    cpuid(7, 0, r);
    if (!want && ((r[1] & 0x01800000) || (r[2] & 0x00400000)) && !GetEnvironmentVariableA("MAVRIK_X86_CPU", NULL, 0))
    {
        printf("info\tleaf7\tRosetta has these flags itself: ebx %#x, ecx %#x\n", r[1], r[2]);
        return;
    }
    check("leaf7", want ? has_leaf7_bits() : !(r[1] & 0x01800000) && !(r[2] & 0x00400000), "ebx %#x, ecx %#x", r[1], r[2]);
    clear_seen();
    RUN(ran = ((ptr_fn)(page + CLWB))(&data));
    if (want) check("clwb", ran == 1 && data == 1234 && !seen_count, "%s", first_seen());
    else check("clwb", !ran && seen_count == 1 && seen[0].code == EXCEPTION_ILLEGAL_INSTRUCTION, "%s", first_seen());
    clear_seen();
    RUN(cpu = ((uint64_t (*)(void))(page + RDPID))());
    if (want) check("rdpid", cpu < si.dwNumberOfProcessors && !seen_count, "processor %llu of %lu, %s",
                    (unsigned long long)cpu, si.dwNumberOfProcessors, first_seen());
    else check("rdpid", seen_count == 1 && seen[0].code == EXCEPTION_ILLEGAL_INSTRUCTION, "%s", first_seen());
}

/* ---------------------------------------------------------------- breakpoints */

static void check_break_off(void)
{
    CONTEXT ctx = {0};
    LARGE_INTEGER freq, t0, t1;
    int i, out = 0, right = 1, nothing = 1, calls = 10000;
    double ns;

    clear_seen();
    for (i = 0; i < 2; i++)
    {
        ctx.ContextFlags = CONTEXT_DEBUG_REGISTERS;
        ctx.Dr0 = (ULONG_PTR)page + STOP;
        ctx.Dr7 = 1;
        if (i) right &= SetThreadContext(GetCurrentThread(), &ctx);
        else arm(page + STOP);
        ((work_fn)(page + WORK))(20, &out);
        right &= out == 42;
        GetThreadContext(GetCurrentThread(), &ctx);
        nothing &= !ctx.Dr0 && !ctx.Dr7;
    }
    arm(page + STOP);
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t0);
    for (i = 0; i < calls; i++) ((work_fn)(page + WORK))(20, &out);
    QueryPerformanceCounter(&t1);
    ns = (t1.QuadPart - t0.QuadPart) * 1e9 / freq.QuadPart / calls;
    check("break-off", right && nothing && !seen_count && ns < 5000, "%s%s, %.0f ns a call, %s", right ? "right result" :
          "wrong result", nothing ? ", reads back as nothing" : ", reads back", ns, first_seen());
    arm(NULL);
}

static void check_contexts(void)
{
    CONTEXT ctx, all;
    HANDLE self = OpenThread(THREAD_ALL_ACCESS, FALSE, GetCurrentThreadId());
    int i, right = 1;

    arm(NULL);                                    /* a handler that clears them */
    RUN(((ptr_fn)(page + READ))((void *)0x10));   /* one that puts back a context of before */
    right &= recovered;
    for (i = 0; i < 2; i++)
    {
        HANDLE thread = i ? self : GetCurrentThread();
        memset(&ctx, 0, sizeof(ctx));
        ctx.ContextFlags = CONTEXT_DEBUG_REGISTERS;
        right &= GetThreadContext(thread, &ctx) && !(ctx.Dr7 & 0xff);
        right &= SetThreadContext(thread, &ctx);
        ctx.Dr0 = (ULONG_PTR)page + STOP;         /* an address left in Dr0, not enabled */
        ctx.Dr7 = 0x400;
        right &= SetThreadContext(thread, &ctx);
        ctx.Dr0 = ctx.Dr7 = 0;
        right &= SetThreadContext(thread, &ctx);
    }
    RtlCaptureContext(&all);
    all.ContextFlags = CONTEXT_ALL;
    right &= GetThreadContext(GetCurrentThread(), &all);
    all.ContextFlags = CONTEXT_DEBUG_REGISTERS;
    right &= SetThreadContext(GetCurrentThread(), &all);
    clear_seen();
    RUN(((void (*)(void))(page + OWN_TRAP))());   /* a program that steps itself */
    right &= seen_count == 1 && seen[0].code == EXCEPTION_SINGLE_STEP;
    CloseHandle(self);
    check("contexts", right, "%s", first_seen());
}

static void check_break_self(void)
{
    CONTEXT ctx = {0};
    DWORD tid = GetCurrentThreadId();
    int i, out = 0, right = 1, stopped, armed, cleared;

    clear_seen();
    arm(page + STOP);
    ctx.ContextFlags = CONTEXT_DEBUG_REGISTERS;
    GetThreadContext(GetCurrentThread(), &ctx);
    armed = ctx.Dr0 == (ULONG_PTR)page + STOP && (ctx.Dr7 & 0xff) == 1;
    for (i = 0; i < 3; i++)
    {
        ((work_fn)(page + WORK))(20, &out);
        right &= out == 42;
    }
    stopped = stops(3, tid, 20);
    ctx.Dr0 = ctx.Dr7 = 0;
    SetThreadContext(GetCurrentThread(), &ctx);
    i = seen_count;
    ((work_fn)(page + WORK))(20, &out);
    cleared = seen_count == i && out == 42;
    check("break-self", stopped && armed && right && cleared, "%d stop(s) of 3, %s%s%s, %s", (int)min(seen_count, 3),
          armed ? "reads back" : "reads back as nothing", right ? "" : ", wrong result",
          cleared ? ", cleared" : ", still there once cleared", first_seen());
    arm(NULL);
}

static void check_break_fault(void)
{
    int value = 0, ok;

    clear_seen();
    fault_arms = page + READ;
    RUN(value = ((ptr_fn)(page + READ))((void *)0x10));
    fault_arms = NULL;
    ok = value == 42 && seen_count == 2 && seen[0].code == EXCEPTION_ACCESS_VIOLATION &&
         seen[1].code == EXCEPTION_SINGLE_STEP && seen[1].addr == (ULONG_PTR)page + READ;
    check("break-fault", ok, "result %d, %s", value, first_seen());
    arm(NULL);
}

static void check_break_flags(void)
{
    uint64_t flags;
    int out = 0, pushed, fault, own, iret, int3;

    arm(page + STOP);
    clear_seen();
    flags = ((work_fn)(page + WORK))(20, &out);
    pushed = !(flags & TRAP_FLAG) && out == 42 && stops(1, GetCurrentThreadId(), 20);
    clear_seen();
    RUN(((ptr_fn)(page + READ))((void *)0x10));
    fault = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && !(seen[0].flags & TRAP_FLAG);
    arm(page + STOP);
    clear_seen();
    RUN(((void (*)(void))(page + OWN_TRAP))());
    own = seen_count == 1 && seen[0].code == EXCEPTION_SINGLE_STEP && seen[0].addr == (ULONG_PTR)page + OWN_TRAP_AT;
    clear_seen();
    RUN(((void (*)(void))(page + IRET))());
    iret = seen_count == 1 && seen[0].code == EXCEPTION_SINGLE_STEP && seen[0].addr == (ULONG_PTR)page + IRET_TRAP_AT;
    clear_seen();
    RUN(((void (*)(void))(page + INT3))());
    int3 = seen_count == 1 && seen[0].code == EXCEPTION_BREAKPOINT && seen[0].addr == (ULONG_PTR)page + INT3;
    check("break-flags", pushed && fault && own && iret && int3, "PUSHF %s, a fault's context %s, the program's own trap "
          "flag %s, by IRET %s, INT3 %s", pushed ? "clean" : "wrong", fault ? "clean" : "wrong", own ? "works" : "lost",
          iret ? "works" : "lost", int3 ? "works" : "lost");
    arm(NULL);
}

static void check_break_border(void)
{
    static const BYTE code[] = {0xb8, 0x01, 0x00, 0x00, 0x00, 0x90, 0xc3};   /* mov eax,1; nop; ret */
    BYTE *pages = VirtualAlloc(NULL, 0x2000, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE), *start = pages + 0xffe;
    HANDLE self = OpenThread(THREAD_ALL_ACCESS, FALSE, GetCurrentThreadId());
    CONTEXT ctx = {0};
    int i, stopped = 0;

    memcpy(start, code, sizeof(code));
    FlushInstructionCache(GetCurrentProcess(), start, sizeof(code));
    ctx.ContextFlags = CONTEXT_DEBUG_REGISTERS;
    ctx.Dr0 = (ULONG_PTR)start + 5;
    ctx.Dr1 = (ULONG_PTR)pages;       /* the second time the page before is guarded too */
    for (i = 0; i < 2; i++)
    {
        ctx.Dr7 = i ? 5 : 1;
        SetThreadContext(i ? self : GetCurrentThread(), &ctx);
        clear_seen();
        stopped += ((int (*)(void))start)() == 1 && seen_count == 1 && seen[0].addr == (ULONG_PTR)start + 5;
    }
    arm(NULL);
    check("break-border", stopped == 2, "%d of 2 stopped, last: %s", stopped, first_seen());
    CloseHandle(self);
    VirtualFree(pages, 0, MEM_RELEASE);
}

struct worker
{
    HANDLE thread, ready, go;
    DWORD  tid;
    int    rounds, wrong, out;
};

static DWORD WINAPI pass_thread(void *arg)
{
    struct worker *w = arg;
    int i, out;
    for (i = 0; i < w->rounds; i++)
    {
        out = 0;
        ((work_fn)(page + WORK))(i, &out);
        if (out != (i + 1) * 2) w->wrong++;
    }
    return 0;
}

static void check_break_pass(void)
{
    struct worker w[3] = {{0}};
    int i, wrong = 0, passed, out = 0;

    arm(page + STOP);
    clear_seen();
    for (i = 0; i < 3; i++)
    {
        w[i].rounds = 1000;
        w[i].thread = CreateThread(NULL, 0, pass_thread, &w[i], 0, NULL);
    }
    for (i = 0; i < 3; i++)
    {
        if (WaitForSingleObject(w[i].thread, 60000)) wrong++;
        wrong += w[i].wrong;
        CloseHandle(w[i].thread);
    }
    passed = !wrong && !seen_count;
    clear_seen();
    ((work_fn)(page + WORK))(20, &out);
    check("break-pass", passed && out == 42 && stops(1, GetCurrentThreadId(), 20),
          "3 threads, 1000 times each: %d wrong; the owner: %s", wrong, first_seen());
    arm(NULL);
}

static DWORD WINAPI churn_thread(void *arg)
{
    struct worker *w = arg;
    int i;
    for (i = 0; i < w->rounds; i++)
    {
        arm(page + STOP);
        arm(NULL);
    }
    return 0;
}

static void check_break_churn(void)
{
    struct worker w[4] = {{0}};
    int i, wrong = 0;

    clear_seen();
    for (i = 0; i < 4; i++)
    {
        w[i].rounds = i < 2 ? 5000 : 50000;
        w[i].thread = CreateThread(NULL, 0, i < 2 ? churn_thread : pass_thread, &w[i], 0, NULL);
    }
    for (i = 0; i < 4; i++)
    {
        if (WaitForSingleObject(w[i].thread, 60000)) wrong++;
        wrong += w[i].wrong;
        CloseHandle(w[i].thread);
    }
    check("break-churn", !wrong && !seen_count, "%d wrong, %s", wrong, first_seen());
}

/* reads the context of w->tid over and over, suspended and not, as a garbage collector does */
static DWORD WINAPI reader_thread(void *arg)
{
    struct worker *w = arg;
    HANDLE thread = OpenThread(THREAD_GET_CONTEXT | THREAD_SUSPEND_RESUME, FALSE, w->tid);
    CONTEXT ctx;

    while (WaitForSingleObject(w->go, 0))
    {
        SuspendThread(thread);
        ctx.ContextFlags = CONTEXT_ALL;
        if (!GetThreadContext(thread, &ctx) || (ctx.EFlags & TRAP_FLAG)) w->wrong++;
        ResumeThread(thread);
        w->rounds++;
    }
    CloseHandle(thread);
    return 0;
}

static void check_break_read(void)
{
    struct worker w = {0};
    int i, out, right = 0, rounds = 200;

    w.tid = GetCurrentThreadId();
    w.go = CreateEventA(NULL, TRUE, FALSE, NULL);
    arm(page + STOP);
    clear_seen();
    w.thread = CreateThread(NULL, 0, reader_thread, &w, 0, NULL);
    while (!*(volatile int *)&w.rounds) Sleep(1);
    for (i = 0; i < rounds; i++)
    {
        out = 0;
        ((work_fn)(page + WORK))(20, &out);
        right += out == 42;
        if (i % 10 == 9) Sleep(1);   /* read in a system call too */
    }
    SetEvent(w.go);
    WaitForSingleObject(w.thread, 60000);
    CloseHandle(w.thread);
    CloseHandle(w.go);
    check("break-read", right == rounds && stops(rounds, w.tid, 20) && !w.wrong,
          "%ld stop(s) of %d, %d right, %d of %d reads wrong", seen_count, rounds, right, w.wrong, w.rounds);
    arm(NULL);
}

static DWORD WINAPI protect_thread(void *arg)
{
    struct worker *w = arg;
    MEMORY_BASIC_INFORMATION info;
    DWORD old;

    VirtualQuery(page, &info, sizeof(info));
    if (info.Protect != PAGE_EXECUTE_READWRITE) w->wrong |= 1;
    if (!VirtualProtect(page, 0x1000, PAGE_READWRITE, &old) || old != PAGE_EXECUTE_READWRITE) w->wrong |= 2;
    ((volatile BYTE *)page)[STOP] = 0x90;
    if (!VirtualProtect(page, 0x1000, PAGE_EXECUTE_READ, &old) || old != PAGE_READWRITE) w->wrong |= 4;
    return 0;
}

static void check_break_protect(void)
{
    struct worker w = {0};
    int out = 0, stopped;
    DWORD old;

    arm(page + STOP);
    clear_seen();
    w.thread = CreateThread(NULL, 0, protect_thread, &w, 0, NULL);
    if (WaitForSingleObject(w.thread, 60000)) w.wrong |= 8;
    CloseHandle(w.thread);
    ((work_fn)(page + WORK))(20, &out);
    stopped = out == 42 && stops(1, GetCurrentThreadId(), 20);
    /* the page is read-only now: a write must fault, and once it is made writable, not */
    clear_seen();
    RUN(((volatile BYTE *)page)[0] = 0xcc);
    if (seen_count != 1 || seen[0].code != EXCEPTION_ACCESS_VIOLATION || seen[0].info0 != 1) w.wrong |= 16;
    VirtualProtect(page, 0x1000, PAGE_EXECUTE_READWRITE, &old);
    clear_seen();
    RUN(((volatile BYTE *)page)[0] = 0xcc);
    if (seen_count) w.wrong |= 32;
    check("break-protect", stopped && !w.wrong, "%s, page checks %#x", stopped ? "stopped" : "no stop", w.wrong);
    arm(NULL);
}

static DWORD WINAPI armed_thread(void *arg)
{
    struct worker *w = arg;
    arm(page + STOP);
    if (!w) return 0;
    SetEvent(w->ready);
    WaitForSingleObject(w->go, INFINITE);
    return 0;
}

static void check_break_exit(void)
{
    struct worker w = {0}, killed;
    int i, out = 0, clean;
    HANDLE thread;

    clear_seen();
    for (i = 0; i < 100; i++)
    {
        thread = CreateThread(NULL, 0, armed_thread, NULL, 0, NULL);
        WaitForSingleObject(thread, 60000);
        CloseHandle(thread);
    }
    w.ready = CreateEventA(NULL, FALSE, FALSE, NULL);
    w.go = CreateEventA(NULL, FALSE, FALSE, NULL);
    for (i = 0; i < 5; i++)
    {
        killed = w;
        killed.thread = CreateThread(NULL, 0, armed_thread, &killed, 0, NULL);
        WaitForSingleObject(killed.ready, 60000);
        TerminateThread(killed.thread, 0);
        WaitForSingleObject(killed.thread, 60000);
        CloseHandle(killed.thread);
    }
    /* threads that take over the ended ones' ids and memory must not stop */
    for (i = 0; i < 20; i++)
    {
        struct worker next = {0};
        next.rounds = 1;
        next.thread = CreateThread(NULL, 0, pass_thread, &next, 0, NULL);
        WaitForSingleObject(next.thread, 60000);
        CloseHandle(next.thread);
        w.wrong += next.wrong;
    }
    clean = !seen_count && !w.wrong;
    arm(page + STOP);
    ((work_fn)(page + WORK))(20, &out);
    check("break-exit", clean && out == 42 && stops(1, GetCurrentThreadId(), 20), "after 100 ended and 5 killed threads: "
          "%s, then %s", clean ? "clean" : "a stray stop", first_seen());
    arm(NULL);
    CloseHandle(w.ready);
    CloseHandle(w.go);
}

static DWORD WINAPI endless_thread(void *arg)
{
    int i, out;
    InterlockedIncrement((LONG *)arg);
    for (i = 0;; i = (i + 1) & 0xffff) ((work_fn)(page + WORK))(i, &out);
    return 0;
}

/* a killed thread must not hold a lock of the page code's: the next VirtualProtect() would never return */
static void check_break_kill(void)
{
    int i, j, out = 0, rounds = 300;
    volatile LONG running;
    HANDLE threads[2];
    DWORD old;

    arm(page + STOP);
    clear_seen();
    for (i = 0; i < rounds; i++)
    {
        running = 0;
        for (j = 0; j < 2; j++) threads[j] = CreateThread(NULL, 0, endless_thread, (void *)&running, 0, NULL);
        while (running < 2) Sleep(1);   /* a thread killed while it starts would leave the loader's lock held */
        Sleep(i % 3);
        for (j = 0; j < 2; j++) TerminateThread(threads[j], 0);
        WaitForMultipleObjects(2, threads, TRUE, INFINITE);
        for (j = 0; j < 2; j++) CloseHandle(threads[j]);
        VirtualProtect(page, 0x1000, PAGE_EXECUTE_READWRITE, &old);
    }
    Sleep(50);   /* a killed thread counts as ended a moment before it stops running */
    clear_seen();
    ((work_fn)(page + WORK))(20, &out);
    check("break-kill", out == 42 && stops(1, GetCurrentThreadId(), 20), "%d rounds, then %s", rounds, first_seen());
    arm(NULL);
}

/* ---------------------------------------------------------------- faults and memory */

/* cpuid leaf rcx into [rdx], with its first four bytes encrypted: the ADD before it decrypts them. The byte that stands
 * for the CPUID's first is a one-byte instruction (a NOP). The eight bytes after the CPUID make a non-canonical
 * address, or a kernel one when the last three are ff. */
static const BYTE cpuid_stub[] = {0x53, 0x49, 0x89, 0xd0,                  /* push rbx; mov r8,rdx */
                                  0x89, 0xc8, 0x31, 0xc9,                  /* mov eax,ecx; xor ecx,ecx */
                                  0x81, 0x05, 0x00, 0x00, 0x00, 0x00, 0x7f, 0x56, 0x34, 0x12,  /* add dword [rip+0],key */
                                  0x0f, 0xa2, 0x41, 0x89, 0x00,            /* cpuid; mov [r8],eax */
                                  0x5b, 0xc3, 0xcc, 0xcc, 0xcc, 0xcc};     /* pop rbx; ret */

static void check_rewritten_cpuid(const char *name, BYTE padding)
{
    BYTE *code = page + 0x800;
    unsigned int want[4], got, i, right = 0;
    DWORD plain, key = 0x1234567f;

    cpuid(0x80000002, 0, want);
    memcpy(code, cpuid_stub, sizeof(cpuid_stub));
    memset(code + sizeof(cpuid_stub) - 4, padding, 4);
    memcpy(&plain, cpuid_stub + 18, 4);
    clear_seen();
    for (i = 0; i < 1000; i++)
    {
        *(volatile DWORD *)(code + 18) = plain - key;
        FlushInstructionCache(GetCurrentProcess(), code, sizeof(cpuid_stub));
        got = 0;
        RUN(((void (*)(int, unsigned int *))code)(0x80000002, &got));
        if (recovered) break;
        right += got == want[0];
    }
    check(name, right == 1000, "%u of 1000 right (%.4s), %s", right, (char *)&got, first_seen());
}

static void check_bad_address(void)
{
    int read, write;

    clear_seen();
    RUN(((ptr_fn)(page + READ))((void *)0x1234567812345678));
    read = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && !seen[0].info0 && seen[0].info1 == ~0ull;
    clear_seen();
    RUN(((ptr_fn)(page + WRITE))((void *)0x8765432112345678));
    write = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && !seen[0].info0 && seen[0].info1 == ~0ull;
    check("bad-address", read && write, "read %s, write %s, last: %s", read ? "ok" : "wrong", write ? "ok" : "wrong",
          first_seen());
}

static void check_access(void)
{
    BYTE *data = VirtualAlloc(NULL, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_READONLY);
    BYTE *plain = VirtualAlloc(NULL, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    int read, write, exec, high;

    clear_seen();
    RUN(((ptr_fn)(page + READ))((void *)0x10));
    read = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && seen[0].info0 == 0 && seen[0].info1 == 0x10 &&
           seen[0].addr == (ULONG_PTR)page + READ;
    clear_seen();
    RUN(((ptr_fn)(page + WRITE))(data + 8));
    write = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && seen[0].info0 == 1 &&
            seen[0].info1 == (ULONG_PTR)data + 8;
    clear_seen();
    RUN(((ptr_fn)(page + WRITE))((void *)0xffffff0012345678));
    high = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && seen[0].info0 == 1 &&
           seen[0].info1 == 0xffffff0012345678;
    clear_seen();
    plain[0] = 0xc3;
    RUN(((void (*)(void))plain)());
    exec = seen_count == 1 && seen[0].code == EXCEPTION_ACCESS_VIOLATION && seen[0].info0 == 8 &&
           seen[0].info1 == (ULONG_PTR)plain;
    check("access", read && write && high && exec, "read %s, write %s, write to a kernel address %s, execute %s",
          read ? "ok" : "wrong", write ? "ok" : "wrong", high ? "ok" : "wrong", exec ? "ok" : "wrong");
    VirtualFree(data, 0, MEM_RELEASE);
    VirtualFree(plain, 0, MEM_RELEASE);
}

static void check_guard(void)
{
    BYTE *data = VirtualAlloc(NULL, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE | PAGE_GUARD);
    MEMORY_BASIC_INFORMATION info;

    clear_seen();
    RUN(((ptr_fn)(page + WRITE))(data + 16));
    VirtualQuery(data, &info, sizeof(info));
    check("guard", !recovered && seen_count == 1 && seen[0].code == STATUS_GUARD_PAGE_VIOLATION && seen[0].info0 == 1 &&
          seen[0].info1 == (ULONG_PTR)data + 16 && info.Protect == PAGE_READWRITE, "%s", first_seen());
    VirtualFree(data, 0, MEM_RELEASE);
}

static void check_watch(int want)
{
    BYTE *data = VirtualAlloc(NULL, 0x10000, MEM_COMMIT | MEM_RESERVE | MEM_WRITE_WATCH, PAGE_EXECUTE_READWRITE);
    void *written[16];
    ULONG_PTR count = 16, total;
    ULONG size;
    int first, out = 0, stopped, breakpoint;
    BYTE *old_page = page;

    ResetWriteWatch(data, 0x10000);
    clear_seen();
    data[0x3000] = 1;
    data[0x7000] = 1;
    GetWriteWatch(WRITE_WATCH_FLAG_RESET, data, 0x10000, written, &count, &size);
    first = count == 2 && written[0] == data + 0x3000 && written[1] == data + 0x7000 && !seen_count;
    total = count;
    /* a breakpoint on a watched page, and a write to that page while it is armed */
    memcpy(data + 0x1000, page, 0x1000);
    page = data + 0x1000;
    ResetWriteWatch(data, 0x10000);
    arm(page + STOP);
    ((work_fn)(page + WORK))(20, &out);
    stopped = out == 42 && (want ? stops(1, GetCurrentThreadId(), 20) : !seen_count);
    count = 16;
    GetWriteWatch(0, data, 0x10000, written, &count, &size);
    breakpoint = !count;
    page[0] = 0xcc;
    count = 16;
    GetWriteWatch(0, data, 0x10000, written, &count, &size);
    breakpoint = breakpoint && count == 1 && written[0] == page;
    check("watch", first && stopped && breakpoint, "%d of 2 written pages, a breakpoint there is %s, watched beside a breakpoint: %s", (int)total,
          stopped ? "right" : "wrong", breakpoint ? "ok" : "wrong");
    arm(NULL);
    page = old_page;
    VirtualFree(data, 0, MEM_RELEASE);
}

static void time_faults(int count)
{
    LARGE_INTEGER freq, t0, t1;
    int i, pages = 1024;
    BYTE *data = VirtualAlloc(NULL, pages * 0x1000, MEM_COMMIT | MEM_RESERVE | MEM_WRITE_WATCH, PAGE_READWRITE);
    double sum = 0;

    QueryPerformanceFrequency(&freq);
    quiet = 1;
    QueryPerformanceCounter(&t0);
    for (i = 0; i < count; i++) ((ptr_fn)(page + READ))((void *)0x10);
    QueryPerformanceCounter(&t1);
    quiet = 0;
    printf("time\taccess violation\t%d\t%.0f ns each\n", count, (t1.QuadPart - t0.QuadPart) * 1e9 / freq.QuadPart / count);
    for (i = 0; i < count; i += pages)
    {
        int j;
        ResetWriteWatch(data, pages * 0x1000);
        QueryPerformanceCounter(&t0);
        for (j = 0; j < pages; j++) data[j * 0x1000] = 1;
        QueryPerformanceCounter(&t1);
        sum += t1.QuadPart - t0.QuadPart;
    }
    printf("time\twatched write\t%d\t%.0f ns each\n", i, sum * 1e9 / freq.QuadPart / i);
}

int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "";
    int n = argc > 2 ? atoi(argv[2]) : 0;
    unsigned int r[4];

    if (!strcmp(mode, "leaf"))
    {
        char args[32];
        snprintf(args, sizeof(args), "leaf %d", n - 1);
        if (n > 0) return start_copy(args);
        cpuid(7, 0, r);
        printf("leaf\tebx %#x, ecx %#x\n", r[1], r[2]);
        return has_leaf7_bits();
    }
    AddVectoredExceptionHandler(1, handler);
    page = make_page();
    if (!strcmp(mode, "time"))
    {
        time_faults(n);
        return 0;
    }
    checked = GetTickCount();
    CloseHandle(CreateThread(NULL, 0, watchdog, NULL, 0, NULL));
    n = !strcmp(mode, "x86");
    if (!strcmp(mode, "contexts")) check_contexts();
    else if (n || !strcmp(mode, "plain"))
    {
        check_flags(n);
        if (n)
        {
            int seen_there = start_copy("leaf 1") == 1;
            check("leaf7-grandchild", seen_there, "a child's child %s the bits", seen_there ? "sees" : "does not see");
            check_break_self();
            check_break_fault();
            check_break_flags();
            check_break_border();
            check_break_pass();
            check_break_churn();
            check_break_read();
            check_break_protect();
            check_break_exit();
            check_break_kill();
        }
        else check_break_off();
        check_bad_address();
        check_rewritten_cpuid("rewritten-cpuid", 0xcc);
        check_rewritten_cpuid("rewritten-cpuid2", 0xff);
        check_access();
        check_guard();
        check_watch(n);
    }
    else
    {
        fprintf(stderr, "usage: cpuprobe plain | x86 | contexts | leaf N | time N\n");
        return 2;
    }
    printf("done\t%d\n", failures);
    return failures;
}
