# Test fixture: a real cooked Unreal Engine texture

`T_Worm_D.uexp` and `T_Worm_D.ubulk` are a cooked Texture2D (UE 4.27, 256x256, PF_DXT1, 9 mips; the two largest mips
are in the `.ubulk`). `tests/test_gta_map.py` uses them to check `plugins/ue4tex.py` against real engine output, not
only against textures the test builds itself. The matching `.uasset` is 687 bytes and is not needed.

Source: https://github.com/matyalatte/Matya-Uasset-Samples (folder `4.27`, commit `a7921ca`), made by matyalatte as
free, redistributable test assets. Unchanged copies. This is not game content.

## License (MIT)

Copyright (c) 2022 matyalatte

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
