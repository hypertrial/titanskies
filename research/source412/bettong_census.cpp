// Independent streaming census of concatenated GHCNh pipe-delimited tables.
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unistd.h>
#include <cerrno>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

using View = std::string_view;
struct Group { size_t value, mc, qc, report, source, native; std::string name; unsigned long long count = 0; bool focus = false; };

static bool ends(View s, View suffix) { return s.size() >= suffix.size() && s.substr(s.size()-suffix.size()) == suffix; }
static void emit(View v) { if (std::fwrite(v.data(), 1, v.size(), stdout) != v.size()) throw std::runtime_error("output error"); }
class BufferedLines {
    std::array<char, 1 << 20> buf{};
    size_t pos = 0, end = 0;
public:
    unsigned long long consumed = 0;
    bool append_line(std::string& line) {
        for (;;) {
            if (pos == end) {
                ssize_t received;
                do {
                    received = ::read(STDIN_FILENO, buf.data(), buf.size());
                } while (received < 0 && errno == EINTR);
                if (received < 0) throw std::runtime_error("failed input");
                pos = 0;
                end = static_cast<size_t>(received);
                if (!end) {
                    if (!line.empty()) throw std::runtime_error("unterminated record");
                    return false;
                }
            }
            const char* start = buf.data() + pos;
            const char* nl = static_cast<const char*>(std::memchr(start, '\n', end - pos));
            size_t count = nl ? size_t(nl - start) : end - pos;
            if (count > 16 * 1024 * 1024 - line.size())
                throw std::runtime_error("record exceeds limit");
            line.append(start, count);
            pos += count;
            consumed += count;
            if (nl) {
                ++pos;
                ++consumed;
                return true;
            }
        }
    }
    bool next(std::string& line) {
        line.clear();
        return append_line(line);
    }
};
static std::array<View, 329> split(std::string& line, size_t rem, size_t name, BufferedLines& input) {
    // An embedded newline can grow the string. Construct views only after the
    // last physical line has been consumed and the record width is known.
    std::array<size_t, 329> starts;
    std::array<View, 329> fields;
    size_t n = 0;
    size_t begin = 0, i = 0;
    while (true) {
        if ((n == rem || n == name) && begin < line.size() && line[begin] == '"') {
            i = begin + 1;
            bool closed = false;
            for (;;) {
                if (i == line.size()) {
                    if (n != rem || line.size() >= 16 * 1024 * 1024)
                        throw std::runtime_error("invalid quoted field");
                    line += '\n';
                    i = line.size();
                    input.append_line(line);
                    if (line.compare(i, 8, "STATION|") == 0)
                        throw std::runtime_error("header inside unfinished remark");
                    if (!line.empty() && line.back() == '\r') line.pop_back();
                    continue;
                }
                // Some quoted REM fields use backslash escapes. Consume pairs
                // without unescaping the stored bytes or changing column offsets.
                if (n == rem && line[i] == '\\' && i + 1 < line.size() &&
                    (line[i + 1] == '\\' || line[i + 1] == '"')) {
                    i += 2;
                    continue;
                }
                if (line[i++] != '"') continue;
                if (i < line.size() && line[i] == '"') { ++i; continue; }
                closed = true; break;
            }
            if (!closed || (i < line.size() && line[i] != '|')) throw std::runtime_error("malformed quoted field");
        } else {
            i = begin;
            while (i < line.size() && line[i] != '|') {
                if (line[i] == '"') throw std::runtime_error("unexpected quote");
                ++i;
            }
        }
        if (n == fields.size()) throw std::runtime_error("wrong field count");
        starts[n++] = begin;
        if (i == line.size()) break;
        begin = i + 1;
    }
    if (n != 329) throw std::runtime_error("wrong field count");
    if (line.find('\0') != std::string::npos) throw std::runtime_error("NUL in record");
    for (size_t j = 0; j < n; ++j) {
        size_t end = j + 1 == n ? line.size() : starts[j + 1] - 1;
        fields[j] = View(line.data() + starts[j], end - starts[j]);
    }
    return fields;
}
int main(int argc, char** argv) {
    try {
        const bool audit = argc == 2 && View(argv[1]) == "--members";
        if (argc != 1 && !audit) throw std::runtime_error("invalid arguments");
        std::setvbuf(stdout, nullptr, _IOFBF, 1 << 20);
        std::string line; std::vector<std::string> header; std::vector<Group> groups;
        size_t rem = size_t(-1), station_name = size_t(-1), station = 0, utc = 0;
        unsigned long long files = 0, row = 0, total = 0;
        std::puts("file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id");
        BufferedLines input;
        // Compare physical payload boundaries with a separately frozen tar index.
        // Count original bytes before stripping CRLF or parsing multiline remarks.
        unsigned long long member_start = 0;
        std::string station_id;
        auto finish = [&](unsigned long long end) {
            if (!audit || !files) return;
            if (std::fprintf(stderr, "member\t%llu\t%llu\t%s\n", files, end - member_start,
                             station_id.empty() ? "-" : station_id.c_str()) < 0)
                throw std::runtime_error("member log error");
        };
        for (;;) {
            auto start = input.consumed;
            if (!input.next(line)) break;
            if (!line.empty() && line.back() == '\r') line.pop_back();
            auto fields = split(line, rem, station_name, input);
            if (fields[0] == "STATION") {
                if (header.empty()) {
                    std::unordered_map<std::string, size_t> index;
                    for (size_t j = 0; j < fields.size(); ++j) {
                        header.emplace_back(fields[j]);
                        if (!index.emplace(header.back(), j).second) throw std::runtime_error("duplicate header");
                    }
                    auto at = [&](const std::string& key) -> size_t { auto it = index.find(key); if (it == index.end()) throw std::runtime_error("missing header " + key); return it->second; };
                    station = at("STATION"); utc = at("DATE"); rem = at("REM");
                    if (index.count("Station_name")) station_name = at("Station_name");
                    for (size_t j = 0; j < header.size(); ++j) if (ends(header[j], "_Source_Code")) {
                        std::string name = header[j].substr(0, header[j].size() - std::strlen("_Source_Code"));
                        groups.push_back({at(name), at(name+"_Measurement_Code"), at(name+"_Quality_Code"), at(name+"_Report_Type"), j, at(name+"_Source_Station_ID"), name, 0, name == "temperature" || name == "wind_speed" || name == "station_level_pressure"});
                    }
                    for (const char* name : {"temperature", "wind_speed", "station_level_pressure"}) {
                        bool found = false; for (const auto& g : groups) if (g.name == name) found = true;
                        if (!found) throw std::runtime_error("missing focus group");
                    }
                    if (groups.empty()) throw std::runtime_error("no source groups");
                } else {
                    for (size_t j = 0; j < fields.size(); ++j) if (fields[j] != header[j]) throw std::runtime_error("header changed");
                }
                finish(start);
                member_start = start;
                station_id.clear();
                ++files; row = 1; continue;
            }
            if (!files) throw std::runtime_error("record before header");
            if (audit) {
                auto id = fields[station];
                if (station_id.empty()) {
                    if (id.size() != 11 || id.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-") != View::npos)
                        throw std::runtime_error("invalid station identity");
                    station_id = id;
                }
                if (id != station_id) throw std::runtime_error("mixed member stations");
            }
            ++row; ++total;
            for (auto& g : groups) if (fields[g.source] == "412") {
                ++g.count;
                if (!g.focus) continue;
                if (std::printf("%llu|%llu|", files, row) < 0) throw std::runtime_error("output error");
                std::array<View, 8> out = {fields[station], fields[utc], View(g.name), fields[g.value], fields[g.mc], fields[g.qc], fields[g.report], fields[g.native]};
                for (size_t k = 0; k < out.size(); ++k) {
                    emit(out[k]);
                    if (std::putchar(k + 1 == out.size() ? '\n' : '|') == EOF) throw std::runtime_error("output error");
                }
            }
        }
        finish(input.consumed);
        if (!total) throw std::runtime_error("empty or failed input");
        std::fprintf(stderr, "files %llu rows %llu\n", files, total);
        for (const auto& g : groups) std::fprintf(stderr, "%s_Source_Code %llu\n", g.name.c_str(), g.count);
        if (std::fflush(stdout) || std::ferror(stderr)) throw std::runtime_error("output flush error");
        return 0;
    } catch (const std::exception& e) { std::fprintf(stderr, "census: %s\n", e.what()); return 1; }
}
