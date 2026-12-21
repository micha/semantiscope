#define _POSIX_C_SOURCE 200809L
#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* A self-contained, bounded JSON parser. No Quint or JavaScript code is linked. */
#define MAX_NODES 16384
#define MAX_LINE (1024 * 1024)
#define SAFE_INT INT64_C(9007199254740991)
typedef enum { OBJECT, ARRAY, STRING, NUMBER, BOOLEAN, NIL } Kind;
typedef struct { Kind kind; const char *start; size_t length; int child, next; } Node;
typedef struct { const char *p; Node nodes[MAX_NODES]; int count; } Json;

static void die(const char *message) {
    fprintf(stderr, "NATIVE_ERROR %s\n", message);
    exit(2);
}
static void whitespace(Json *j) {
    while (*j->p == ' ' || *j->p == '\t' || *j->p == '\n' || *j->p == '\r') j->p++;
}
static int allocate(Json *j, Kind kind, const char *start) {
    if (j->count == MAX_NODES) die("JSON node limit exceeded");
    int n = j->count++;
    j->nodes[n] = (Node){ .kind = kind, .start = start, .child = -1, .next = -1 };
    return n;
}
static int parse_value(Json *j, int depth);
static int parse_string(Json *j) {
    if (*j->p++ != '"') die("expected JSON string");
    int n = allocate(j, STRING, j->p);
    while (*j->p && *j->p != '"') {
        unsigned char c = (unsigned char)*j->p++;
        if (c < 0x20) die("control character in JSON string");
        if (c == '\\') {
            char escape = *j->p++;
            if (!escape) die("unterminated JSON escape");
            if (escape == 'u') {
                for (int i = 0; i < 4; ++i) {
                    if (!isxdigit((unsigned char)*j->p)) die("invalid JSON unicode escape");
                    j->p++;
                }
            } else if (!strchr("\"\\/bfnrt", escape)) die("invalid JSON escape");
        }
    }
    if (*j->p != '"') die("unterminated JSON string");
    j->nodes[n].length = (size_t)(j->p - j->nodes[n].start);
    j->p++;
    return n;
}
static void append_child(Json *j, int parent, int *last, int child) {
    if (*last < 0) j->nodes[parent].child = child;
    else j->nodes[*last].next = child;
    *last = child;
}
static int parse_value(Json *j, int depth) {
    if (depth > 64) die("JSON nesting limit exceeded");
    whitespace(j);
    const char *start = j->p;
    if (*j->p == '"') return parse_string(j);
    if (*j->p == '{' || *j->p == '[') {
        bool object = *j->p++ == '{';
        char close = object ? '}' : ']';
        int n = allocate(j, object ? OBJECT : ARRAY, start), last = -1;
        whitespace(j);
        if (*j->p != close) {
            while (true) {
                if (object) {
                    if (*j->p != '"') die("expected JSON object key");
                    int key = parse_string(j);
                    append_child(j, n, &last, key);
                    whitespace(j);
                    if (*j->p++ != ':') die("expected JSON object colon");
                }
                int value = parse_value(j, depth + 1);
                append_child(j, n, &last, value);
                whitespace(j);
                if (*j->p != ',') break;
                j->p++;
                whitespace(j);
            }
        }
        if (*j->p++ != close) die("expected JSON container end");
        j->nodes[n].length = (size_t)(j->p - start);
        return n;
    }
    if (*j->p == '-' || isdigit((unsigned char)*j->p)) {
        if (*j->p == '-') j->p++;
        if (*j->p == '0') j->p++;
        else {
            if (!isdigit((unsigned char)*j->p)) die("invalid JSON number");
            while (isdigit((unsigned char)*j->p)) j->p++;
        }
        if (*j->p == '.') {
            j->p++;
            if (!isdigit((unsigned char)*j->p)) die("invalid JSON fraction");
            while (isdigit((unsigned char)*j->p)) j->p++;
        }
        if (*j->p == 'e' || *j->p == 'E') {
            j->p++;
            if (*j->p == '+' || *j->p == '-') j->p++;
            if (!isdigit((unsigned char)*j->p)) die("invalid JSON exponent");
            while (isdigit((unsigned char)*j->p)) j->p++;
        }
        int n = allocate(j, NUMBER, start);
        j->nodes[n].length = (size_t)(j->p - start);
        return n;
    }
    const char *word = NULL;
    Kind kind = BOOLEAN;
    if (strncmp(j->p, "true", 4) == 0) word = "true";
    else if (strncmp(j->p, "false", 5) == 0) word = "false";
    else if (strncmp(j->p, "null", 4) == 0) { word = "null"; kind = NIL; }
    if (!word) die("invalid JSON value");
    size_t length = strlen(word);
    j->p += length;
    int n = allocate(j, kind, start);
    j->nodes[n].length = length;
    return n;
}
static void parse(Json *j, const char *line) {
    j->p = line;
    j->count = 0;
    if (strlen(line) > MAX_LINE) die("JSON line limit exceeded");
    (void)parse_value(j, 0);
    whitespace(j);
    if (*j->p) die("trailing JSON input");
}
static bool string_is(const Node *n, const char *wanted) {
    if (n->kind != STRING) return false;
    const char *p = n->start, *end = p + n->length;
    while (p < end) {
        unsigned int c = (unsigned char)*p++;
        if (c == '\\') {
            c = (unsigned char)*p++;
            if (c == 'u') {
                c = 0;
                for (int i = 0; i < 4; ++i) {
                    unsigned char digit = (unsigned char)*p++;
                    c = c * 16 + (isdigit(digit) ? (unsigned)(digit - '0') : (unsigned)(tolower(digit) - 'a' + 10));
                }
            } else if (c == 'b') c = '\b';
            else if (c == 'f') c = '\f';
            else if (c == 'n') c = '\n';
            else if (c == 'r') c = '\r';
            else if (c == 't') c = '\t';
        }
        if (!*wanted || c != (unsigned char)*wanted++) return false;
    }
    return *wanted == '\0';
}
static int field(Json *j, int object, const char *name) {
    if (object < 0 || j->nodes[object].kind != OBJECT) die("expected JSON record");
    int found = -1;
    for (int key = j->nodes[object].child; key >= 0;) {
        int value = j->nodes[key].next;
        if (string_is(&j->nodes[key], name)) {
            if (found >= 0) die("duplicate required JSON field");
            found = value;
        }
        key = j->nodes[value].next;
    }
    if (found < 0) die("missing required JSON field");
    return found;
}
static int envelope(Json *j, const char *tag) {
    int t = field(j, 0, "tag");
    if (!string_is(&j->nodes[t], tag)) die("incorrect Call/Return tag");
    return field(j, 0, "value");
}
static int64_t integer(const Node *n) {
    if (n->kind != NUMBER) die("expected integer");
    for (size_t i = 0; i < n->length; ++i) {
        if (!isdigit((unsigned char)n->start[i]) && !(i == 0 && n->start[i] == '-')) die("expected integer, not fraction or exponent");
    }
    errno = 0;
    char *end;
    int64_t value = strtoll(n->start, &end, 10);
    if (errno || end != n->start + n->length || value < -SAFE_INT || value > SAFE_INT) die("integer outside safe JSON subset");
    return value;
}
static int64_t add(int64_t a, int64_t b) {
    if ((b > 0 && a > SAFE_INT - b) || (b < 0 && a < -SAFE_INT - b)) die("integer arithmetic outside safe JSON subset");
    return a + b;
}
static char *receive_line(char **line, size_t *capacity) {
    ssize_t n = getline(line, capacity, stdin);
    if (n < 0) return NULL;
    if ((size_t)n > MAX_LINE || memchr(*line, '\0', (size_t)n)) die("invalid or oversized wire line");
    while (n && ((*line)[n - 1] == '\n' || (*line)[n - 1] == '\r')) (*line)[--n] = '\0';
    return *line;
}
static int caller(Json *j, const char *request) {
    if (strchr(request, '\n') || strchr(request, '\r')) die("caller request must fit one wire line");
    parse(j, request);
    (void)envelope(j, "Call");
    fprintf(stderr, "NATIVE_CALLER call=%s\n", request);
    puts(request);
    fflush(stdout);
    char *line = NULL;
    size_t capacity = 0;
    if (!receive_line(&line, &capacity)) die("caller did not receive a Return");
    parse(j, line);
    (void)envelope(j, "Return");
    fprintf(stderr, "NATIVE_CALLER return=%s\n", line);
    free(line);
    return 0;
}
static int dependency(Json *j, int64_t bias) {
    char *line = NULL;
    size_t capacity = 0;
    int64_t calls = 0, total = 0;
    while (receive_line(&line, &capacity)) {
        parse(j, line);
        int payload = envelope(j, "Call");
        int numbers = field(j, payload, "numbers");
        int context = field(j, payload, "context");
        (void)integer(&j->nodes[field(j, context, "call")]);
        if (j->nodes[field(j, context, "label")].kind != STRING) die("context.label must be str");
        if (j->nodes[numbers].kind != ARRAY) die("numbers must be List[int]");
        int64_t delta = 0;
        for (int item = j->nodes[numbers].child; item >= 0; item = j->nodes[item].next) delta = add(delta, integer(&j->nodes[item]));
        int64_t next_total = add(total, add(delta, bias));
        int64_t next_calls = add(calls, 1);
        calls = next_calls;
        total = next_total;
        fprintf(stderr, "NATIVE_DEPENDENCY calls=%" PRId64 " total=%" PRId64 " bias=%" PRId64 " request=%s\n", calls, total, bias, line);
        printf("{\"tag\":\"Return\",\"value\":{\"value\":%" PRId64 ",\"ledger\":{\"calls\":%" PRId64 ",\"total\":%" PRId64 "}}}\n", total, calls, total);
        fflush(stdout);
    }
    if (ferror(stdin)) die("dependency input read failed");
    free(line);
    return 0;
}
int main(int argc, char **argv) {
    Json *j = calloc(1, sizeof(*j));
    if (!j) die("allocation failed");
    int result;
    if (argc == 3 && strcmp(argv[1], "caller") == 0) result = caller(j, argv[2]);
    else if ((argc == 2 || argc == 3) && strcmp(argv[1], "dependency") == 0) {
        int64_t bias = 0;
        if (argc == 3) {
            parse(j, argv[2]);
            bias = integer(&j->nodes[0]);
        }
        result = dependency(j, bias);
    } else die("usage: native caller '<Call JSON>' | native dependency [BIAS]");
    free(j);
    return result;
}
