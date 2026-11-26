"""
Rate limiting (tiêu chí 7).

Yêu cầu:
  • Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây (sliding window)
  • Vượt giới hạn → HTTP 429, nên kèm header Retry-After
  • State lưu trong Redis để mọi worker / instance dùng chung và vẫn còn sau khi
    restart agent (script chấm sẽ restart agent để kiểm tra)
"""
import hashlib
import secrets
import time

import redis
from fastapi import HTTPException

from .config import settings
from .redis_client import r


_SLIDING_WINDOW_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
local count = redis.call('ZCARD', KEYS[1])
if count >= limit then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    local retry_after = window
    if oldest[2] then
        retry_after = math.ceil(window - (now - tonumber(oldest[2])))
    end
    if retry_after < 1 then retry_after = 1 end
    return {0, retry_after}
end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('EXPIRE', KEYS[1], window)
return {1, limit - count - 1}
"""


def check_rate_limit(key: str) -> None:
    redis_key = "rate-limit:" + hashlib.sha256(key.encode("utf-8")).hexdigest()
    now = time.time()
    try:
        allowed, retry_after = r.eval(
            _SLIDING_WINDOW_SCRIPT,
            1,
            redis_key,
            now,
            60,
            settings.rate_limit_per_minute,
            f"{now}:{secrets.token_hex(8)}",
        )
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from exc

    if not int(allowed):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )
