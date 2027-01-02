-- A small server: it accepts a few clients at a time. It makes the same mistake as Envoy did in issue 50320: a client that
-- comes while the limit is switched off is not counted, but is taken off the count when it goes. The count is a number
-- without a sign, so below zero it becomes the largest one there is, and no client is accepted any more.
door = {limit = 5, limited = true, open = true, count = 0, served = 0}
inside = {}
function come(who)
  if not door.open or (door.limited and door.count >= door.limit) then return "refused" end
  if door.limited then door.count = (door.count + 1) & 0xffffffff end
  inside[who] = true
  if who:sub(1, 5) ~= "check" then door.served = door.served + 1 end -- our own checks are no clients
  return "accepted " .. door.served
end
function go(who)
  if inside[who] then inside[who] = nil; door.count = (door.count - 1) & 0xffffffff end
  return "closed"
end
for line in io.lines() do
  local good, answer = pcall(function()
    local what, rest = line:match("^(%S+) ?(.*)$")
    if what == "connect" then return come(rest) elseif what == "close" then return go(rest) end
    if what == "do" then assert(load(rest))() return "done" end
    if what == "count" then return door.count end
    return "what?"
  end)
  answer = (good and "" or "error ") .. tostring(answer):gsub("[<>%c]", " "):sub(1, 200)
  io.write("<", answer, ">\n")
  io.flush()
end
