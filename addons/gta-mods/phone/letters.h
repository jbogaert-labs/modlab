// ModLab's own letters of 5 by 7 dots.
#pragma once
inline const char *const *letter(char c)
{
    switch (c) {
    case '$': { static const char *const l[7] = {"..#..", ".####", "#.#..", ".###.", "..#.#", "####.", "..#.."}; return l; }
    case '/': { static const char *const l[7] = {"....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."}; return l; }
    case '+': { static const char *const l[7] = {".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."}; return l; }
    case '\'': { static const char *const l[7] = {"..#..", "..#..", ".#...", ".....", ".....", ".....", "....."}; return l; }
    case '"': { static const char *const l[7] = {".#.#.", ".#.#.", ".....", ".....", ".....", ".....", "....."}; return l; }
    case '>': { static const char *const l[7] = {"#....", ".#...", "..#..", "...#.", "..#..", ".#...", "#...."}; return l; }
    case '<': { static const char *const l[7] = {"...#.", "..#..", ".#...", "#....", ".#...", "..#..", "...#."}; return l; }
    case '%': { static const char *const l[7] = {"##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"}; return l; }
    case 'A': { static const char *const l[7] = {".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"}; return l; }
    case 'B': { static const char *const l[7] = {"####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."}; return l; }
    case 'C': { static const char *const l[7] = {".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."}; return l; }
    case 'D': { static const char *const l[7] = {"####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."}; return l; }
    case 'E': { static const char *const l[7] = {"#####", "#....", "#....", "####.", "#....", "#....", "#####"}; return l; }
    case 'F': { static const char *const l[7] = {"#####", "#....", "#....", "####.", "#....", "#....", "#...."}; return l; }
    case 'G': { static const char *const l[7] = {".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."}; return l; }
    case 'H': { static const char *const l[7] = {"#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"}; return l; }
    case 'I': { static const char *const l[7] = {".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."}; return l; }
    case 'J': { static const char *const l[7] = {"..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."}; return l; }
    case 'K': { static const char *const l[7] = {"#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"}; return l; }
    case 'L': { static const char *const l[7] = {"#....", "#....", "#....", "#....", "#....", "#....", "#####"}; return l; }
    case 'M': { static const char *const l[7] = {"#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"}; return l; }
    case 'N': { static const char *const l[7] = {"#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"}; return l; }
    case 'O': { static const char *const l[7] = {".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."}; return l; }
    case 'P': { static const char *const l[7] = {"####.", "#...#", "#...#", "####.", "#....", "#....", "#...."}; return l; }
    case 'Q': { static const char *const l[7] = {".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"}; return l; }
    case 'R': { static const char *const l[7] = {"####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"}; return l; }
    case 'S': { static const char *const l[7] = {".####", "#....", "#....", ".###.", "....#", "....#", "####."}; return l; }
    case 'T': { static const char *const l[7] = {"#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."}; return l; }
    case 'U': { static const char *const l[7] = {"#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."}; return l; }
    case 'V': { static const char *const l[7] = {"#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."}; return l; }
    case 'W': { static const char *const l[7] = {"#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"}; return l; }
    case 'X': { static const char *const l[7] = {"#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"}; return l; }
    case 'Y': { static const char *const l[7] = {"#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."}; return l; }
    case 'Z': { static const char *const l[7] = {"#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"}; return l; }
    case '0': { static const char *const l[7] = {".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."}; return l; }
    case '1': { static const char *const l[7] = {"..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."}; return l; }
    case '2': { static const char *const l[7] = {".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"}; return l; }
    case '3': { static const char *const l[7] = {"#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."}; return l; }
    case '4': { static const char *const l[7] = {"...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."}; return l; }
    case '5': { static const char *const l[7] = {"#####", "#....", "####.", "....#", "....#", "#...#", ".###."}; return l; }
    case '6': { static const char *const l[7] = {"..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."}; return l; }
    case '7': { static const char *const l[7] = {"#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."}; return l; }
    case '8': { static const char *const l[7] = {".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."}; return l; }
    case '9': { static const char *const l[7] = {".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."}; return l; }
    case '.': { static const char *const l[7] = {".....", ".....", ".....", ".....", ".....", ".##..", ".##.."}; return l; }
    case ',': { static const char *const l[7] = {".....", ".....", ".....", ".....", ".##..", "..#..", ".#..."}; return l; }
    case '!': { static const char *const l[7] = {"..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."}; return l; }
    case '?': { static const char *const l[7] = {".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."}; return l; }
    case ':': { static const char *const l[7] = {".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."}; return l; }
    case '-': { static const char *const l[7] = {".....", ".....", ".....", "#####", ".....", ".....", "....."}; return l; }
    case '*': { static const char *const l[7] = {".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."}; return l; }
    }
    return nullptr;
}
