# Quickstart: Celsius to Fahrenheit Converter

From the project root, with Python 3.11 or later:

```sh
python3 -m unittest -v test_tempconv      # expected: every test ok, exit 0
python3 -c "import tempconv; print(tempconv.to_fahrenheit(100))"        # 212.0
python3 -c "import tempconv; print(tempconv.convert_all([100, 0, -40]))" # [212.0, 32.0, -40.0]
python3 -c "import tempconv; tempconv.to_fahrenheit(-300)"              # ValueError naming -300
```

See [contracts/api.md](contracts/api.md) for the interface and [data-model.md](data-model.md) for validation.
