# Changelog

Generated from Git history by `python scripts/generate_changelog.py`.
Each release lists its non-merge commits, newest first, except commits
that change only CHANGELOG.md; dates are tag dates in UTC.

## [1.1.8](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.7...1.1.8) - 2026-12-15

- Unify list file names, reorganize custom ACL rules and name the test project ([04fe0ba](https://github.com/call518/Squid-Proxy-Docker/commit/04fe0ba3290579378edc4c6b6f996436e7adbf67))

## [1.1.7](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.6...1.1.7) - 2026-12-15

- Allow all destination ports to private networks and Tailscale ([3fd618a](https://github.com/call518/Squid-Proxy-Docker/commit/3fd618aa56784f53edaa55827aa7b0feb413301a))
- Add proxy-health-check.sh and a Windows certificate event check ([3e88d34](https://github.com/call518/Squid-Proxy-Docker/commit/3e88d34a2e1b363f27f2db307ead20012bef2595))

## [1.1.6](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.5...1.1.6) - 2026-12-14

- Rotate Squid logs with logrotate and cron, catching up missed days at start ([32ac754](https://github.com/call518/Squid-Proxy-Docker/commit/32ac75412bd7d8524a90d131bd77b4f7a595eb1e))
- Splice Windows telemetry hosts v10/v20.events.data.microsoft.com ([c4e53d7](https://github.com/call518/Squid-Proxy-Docker/commit/c4e53d715f7d5bda784b475304785b0c3f2decc6))
- Allow SSL-Bump certificate fetching, blocking private destinations ([cb6c284](https://github.com/call518/Squid-Proxy-Docker/commit/cb6c284958c591fd139208e3aafb9061819935c7))
- Allow WebSocket upgrade for localnet clients in squid.conf.template ([e3b5069](https://github.com/call518/Squid-Proxy-Docker/commit/e3b5069ba8556514637cea47878a76f6bae49d58))
- Add CRL generation for Windows Schannel clients (generate-crl.sh) ([29dae26](https://github.com/call518/Squid-Proxy-Docker/commit/29dae260b5eddbd81d27a0382a44a715d623d093))

## [1.1.5](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.4...1.1.5) - 2026-12-13

- Allow CONNECT to port 80 and splice it in SSL Bump mode (e.g. Mihomo) ([2fc7b45](https://github.com/call518/Squid-Proxy-Docker/commit/2fc7b4580f2f6d8a577146d04d7fb73482e24b82))
- Add reload-squid-conf.sh ([354910d](https://github.com/call518/Squid-Proxy-Docker/commit/354910de494b2c3627afbe0041684b1f7b5ee4f8))
- Update squid.conf.template ([d7f8469](https://github.com/call518/Squid-Proxy-Docker/commit/d7f846962126a9de98e76cd49aa78e1f78675f78))
- Update squid.conf.template ([370a7e5](https://github.com/call518/Squid-Proxy-Docker/commit/370a7e531d541ace4ee6d1256d38ffdcaf21c10a))
- Add local AGENTS.md ([b6d1490](https://github.com/call518/Squid-Proxy-Docker/commit/b6d149019e8f2b71bfb6b9afe178451322f56ce7))
- Update squid.conf.template ([1fe16b1](https://github.com/call518/Squid-Proxy-Docker/commit/1fe16b124bc000caa2e2565890887c92c8d6b833))

## [1.1.4](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.3...1.1.4) - 2026-12-12

- Move the main Compose settings, paths and ports into .env ([47bc859](https://github.com/call518/Squid-Proxy-Docker/commit/47bc859a3c00c91ac3aed2d97a6049b5de125e1c))

## [1.1.3](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.2...1.1.3) - 2026-12-12

- Set the SquidStats release once, in .env (SQUIDSTATS\_VERSION) ([bb58f23](https://github.com/call518/Squid-Proxy-Docker/commit/bb58f23b623c9f4d3d79235165eac8e12feafbe2))

## [1.1.2](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.1...1.1.2) - 2026-12-12

- Add start scripts for each setup and rewrite the SquidStats start guide ([fd6e34e](https://github.com/call518/Squid-Proxy-Docker/commit/fd6e34ed1593cadaa3aefb93cea5a38d366198d7))
- Add optional SquidStats monitoring panel as a Compose overlay ([2deafe7](https://github.com/call518/Squid-Proxy-Docker/commit/2deafe7bd3ffd85608736981d23580d1003bbb73))

## [1.1.1](https://github.com/call518/Squid-Proxy-Docker/compare/1.1.0...1.1.1) - 2026-12-12

- Log access in Squid's standard format to access.log and custom format to access\_custom.log ([a53b437](https://github.com/call518/Squid-Proxy-Docker/commit/a53b4370cb5f28ed2b7575aa7ef2e4bf1e14777e))

## [1.1.0](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.9...1.1.0) - 2026-12-12

- Allow the cache manager from localhost before the Safe\_ports check ([f798131](https://github.com/call518/Squid-Proxy-Docker/commit/f79813153f3f2c32c6e30a7cfa09928b4727b698))

## [1.0.9](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.8...1.0.9) - 2026-12-12

- Remove a stale Squid PID file on container start to stop a restart loop ([42c131b](https://github.com/call518/Squid-Proxy-Docker/commit/42c131bb867b0c3280be6ee56e6497b110a92764))

## [1.0.8](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.7...1.0.8) - 2026-12-11

- Add policy-routing gateway script for transparent mode with Squid on another host ([e725407](https://github.com/call518/Squid-Proxy-Docker/commit/e725407b11735e17248dbbbe0b658354c16c52ba))
- Ship squid.conf as squid.conf.template and ignore the local squid.conf ([f62b0e3](https://github.com/call518/Squid-Proxy-Docker/commit/f62b0e377758eebdd319b7a944f511bd882949c2))
- Rotate Squid logs daily inside the container (LOG\_ROTATE\_AT) ([d86f29c](https://github.com/call518/Squid-Proxy-Docker/commit/d86f29c5a16325afe1c9b2d10a288b907f92970e))

## [1.0.7](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.6...1.0.7) - 2026-12-11

- Add BYPASS\_DST to intercept script and document system-wide proxy setup ([d3c5d8e](https://github.com/call518/Squid-Proxy-Docker/commit/d3c5d8e6b0230879bacfe9712f799c3ce97e58c7))
- Update README ([ad2ef27](https://github.com/call518/Squid-Proxy-Docker/commit/ad2ef2784d6d83c5cc2e11482fdcba44164cea22))
- Update README ([417cb95](https://github.com/call518/Squid-Proxy-Docker/commit/417cb9589c6982ede97033e4e4c4b6ffd45e4e8e))
- Update README ([085d2d5](https://github.com/call518/Squid-Proxy-Docker/commit/085d2d5a4b14084ae0a3f488dbe9d5617e7435ef))

## [1.0.6](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.5...1.0.6) - 2026-12-11

- Generate CHANGELOG.md from release tags ([add623f](https://github.com/call518/Squid-Proxy-Docker/commit/add623f3ef3ce3f23de623a8a09ab619c97e983a))
- Add optional SSL-Bump HTTPS caching, transparent mode, docs and tests ([14ebe1c](https://github.com/call518/Squid-Proxy-Docker/commit/14ebe1ce68e4a7dcea1df482d5eafa9cb3fb6bea))

## [1.0.5](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.4...1.0.5) - 2026-12-11

- Fix cache/log permission errors and pin squid-openssl image to 7.7 ([bc6f3d6](https://github.com/call518/Squid-Proxy-Docker/commit/bc6f3d644bdd6c7d4acb35aece3997cec047367b))

## [1.0.4](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.3...1.0.4) - 2026-12-11

- Switch to custom squid-openssl image built from Ubuntu 26.04 ([88f1a71](https://github.com/call518/Squid-Proxy-Docker/commit/88f1a712dc1a0c6d7fab9bb5785b8ff22c5a13f9))

## [1.0.3](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.2...1.0.3) - 2026-12-11

- Update Squid Version and configurations ([31be6c7](https://github.com/call518/Squid-Proxy-Docker/commit/31be6c75a0488a6f97ea71a07cfd5a234e2ec0c8))

## [1.0.2](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.1...1.0.2) - 2026-01-31

- Update ([3280cb7](https://github.com/call518/Squid-Proxy-Docker/commit/3280cb770010b97fa39ecb723303d9a488841e9b))

## [1.0.1](https://github.com/call518/Squid-Proxy-Docker/compare/1.0.0...1.0.1) - 2026-01-31

- Update ([8a14c64](https://github.com/call518/Squid-Proxy-Docker/commit/8a14c64ddf48c98d238d2c21d45f8ffc9a509c11))
- Update ([3de6978](https://github.com/call518/Squid-Proxy-Docker/commit/3de6978a8585e91ec7b858224f91e1f9dec28819))

## [1.0.0](https://github.com/call518/Squid-Proxy-Docker/commits/1.0.0) - 2026-01-30

- Update External Port - 13128 to 3128 ([8cfd9fd](https://github.com/call518/Squid-Proxy-Docker/commit/8cfd9fdc3c571fb740183434e03abb9e217b7ce4))
- Initial commit ([643f5f9](https://github.com/call518/Squid-Proxy-Docker/commit/643f5f9bd01c640d901e61880de9d6db5b3392c8))
