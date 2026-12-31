# Runs tools/demo.py together with the sensor emulator, no compiler needed on the host.
FROM alpine:3.20 AS sim
RUN apk add --no-cache g++ cmake make
COPY firmware /firmware
RUN cmake -S /firmware -B /build -DCMAKE_EXE_LINKER_FLAGS=-static && cmake --build /build

FROM python:3.13-slim
RUN pip install --no-cache-dir httpx==0.29.0
COPY --from=sim /build/sim /build/sensor /build/core_tests /usr/local/bin/
COPY tools/demo.py tools/lab3.py tools/lab4.py tools/wokwi.py /
ENTRYPOINT ["python", "/demo.py"]
