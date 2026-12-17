# API Scout · 50 / 100

{'Healthy': 1, 'Degraded': 1, 'Auth-required': 1, 'Failing': 1}

- Healthy · GET http://127.0.0.1:8099/ok · {'200': 2}
- Degraded · GET http://127.0.0.1:8099/slow · {'200': 2}
- Auth-required · GET http://127.0.0.1:8099/auth · {'401': 2}
- Failing · GET http://127.0.0.1:8099/broken · {'500': 2}