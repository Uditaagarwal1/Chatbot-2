import time

from gevent import sleep


ADMISSION_LUA = """
local queue_key = KEYS[1]
local active_key = KEYS[2]
local queue_max = tonumber(ARGV[1])
local active_max = tonumber(ARGV[2])
local qttl = tonumber(ARGV[3])

local q = tonumber(redis.call('GET', queue_key) or '0')
if q >= queue_max then
  return {0, q, tonumber(redis.call('GET', active_key) or '0')}
end
redis.call('INCR', queue_key)
redis.call('EXPIRE', queue_key, qttl)

local a = tonumber(redis.call('GET', active_key) or '0')
if a < active_max then
  redis.call('DECR', queue_key)
  redis.call('INCR', active_key)
  redis.call('EXPIRE', active_key, qttl)
  return {1, tonumber(redis.call('GET', queue_key) or '0'), tonumber(redis.call('GET', active_key) or '0')}
end
return {2, tonumber(redis.call('GET', queue_key) or '0'), a}
"""

PROMOTE_LUA = """
local queue_key = KEYS[1]
local active_key = KEYS[2]
local active_max = tonumber(ARGV[1])
local qttl = tonumber(ARGV[2])

local a = tonumber(redis.call('GET', active_key) or '0')
if a < active_max then
  redis.call('DECR', queue_key)
  if tonumber(redis.call('GET', queue_key) or '0') < 0 then redis.call('SET', queue_key, 0) end
  redis.call('INCR', active_key)
  redis.call('EXPIRE', queue_key, qttl)
  redis.call('EXPIRE', active_key, qttl)
  return 1
end
return 0
"""

RELEASE_LUA = """
local active_key = KEYS[1]
redis.call('DECR', active_key)
if tonumber(redis.call('GET', active_key) or '0') < 0 then redis.call('SET', active_key, 0) end
return 1
"""

RATE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local win = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])

redis.call('ZREMRANGEBYSCORE', key, 0, now - win)
local c = redis.call('ZCARD', key)
if c >= limit then
  return 0
end
redis.call('ZADD', key, now, tostring(now) .. '-' .. redis.call('INCR', key .. ':seq'))
redis.call('EXPIRE', key, win + 5)
redis.call('EXPIRE', key .. ':seq', win + 5)
return 1
"""


class CapacityManager:
    def __init__(self, redis_client, settings):
        self.redis = redis_client
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.redis is not None

    def check_rate_limit(self, client_id: str) -> bool:
        if not self.enabled:
            return True
        now = int(time.time())
        key = f"chatbot:ratelimit:{client_id}"
        allowed = self.redis.eval(
            RATE_LUA,
            1,
            key,
            now,
            self.settings.rate_limit_window_sec,
            self.settings.rate_limit_rpm,
        )
        return int(allowed) == 1

    def acquire_slot(self) -> tuple[bool, str]:
        if not self.enabled:
            # Local development fallback: allow chat requests when Redis
            # is unavailable instead of hard-failing with 503.
            return True, "local_no_redis"

        queue_key = "chatbot:queue_count"
        active_key = "chatbot:active_count"
        ttl = max(self.settings.queue_wait_timeout_sec + 30, 90)

        result = self.redis.eval(
            ADMISSION_LUA,
            2,
            queue_key,
            active_key,
            self.settings.max_queue_size,
            self.settings.max_active_users,
            ttl,
        )
        state = int(result[0])
        if state == 0:
            return False, "server_busy"
        if state == 1:
            return True, "active"

        deadline = time.time() + self.settings.queue_wait_timeout_sec
        while time.time() < deadline:
            promoted = int(self.redis.eval(PROMOTE_LUA, 2, queue_key, active_key, self.settings.max_active_users, ttl))
            if promoted == 1:
                return True, "queued"
            sleep(0.2)

        self.redis.decr(queue_key)
        if int(self.redis.get(queue_key) or "0") < 0:
            self.redis.set(queue_key, 0)
        return False, "queue_timeout"

    def release_slot(self) -> None:
        if self.enabled:
            self.redis.eval(RELEASE_LUA, 1, "chatbot:active_count")

    def snapshot(self):
        if not self.enabled:
            return None, None
        queue_count = int(self.redis.get("chatbot:queue_count") or "0")
        active_count = int(self.redis.get("chatbot:active_count") or "0")
        return active_count, queue_count
