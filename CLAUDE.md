# Working in this repository

This project generates streaming FFTs in Verilog for the GF180MCU process.

- Never add `Co-Authored-By` trailers, session links, "Generated with" lines or any other AI attribution to commits or pull requests. Commit under the owner's Git identity.
- Work on a branch and open a pull request. Never push to `main`.
- Never loosen, skip or delete a check to make it pass. Changes to tests, the reference model, layout settings, scripts or workflows need the owner's approval.
- Do not read or copy source code from ZipCPU's `dblclockfft`. It is LGPLv3, and this project is Apache-2.0. Work from published papers.
- Write Verilog that Yosys, Verilator and Icarus all accept. Never declare ports or nets `signed`, because OpenSTA cannot read the keyword in the netlist. Use `$signed()` inside expressions.

Run the fast checks with:

```
pip install -r requirements.txt
verilator --lint-only -Wall rtl/*.v
python3 -m pytest tests
```
