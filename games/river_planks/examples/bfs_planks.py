def make_move(x, y, board, planks):
    directions = [("right", 1, 0), ("down", 0, 1), ("left", -1, 0), ("up", 0, -1)]
    # Каждой доске соответствует свой бит. Повторный визит ничего не даёт.
    bits = {}
    for cx, column in enumerate(board):
        for cy, cell in enumerate(column):
            if cell == 1:
                bits[cx, cy] = 1 << len(bits)

    queue = [(x, y, planks, 0, "stay")]
    seen = {(x, y, planks, 0)}
    for cx, cy, stock, picked, first in queue:
        if board[cx][cy] == 2:
            return first
        for action, dx, dy in directions:
            nx, ny = cx + dx, cy + dy
            cell = board[nx][ny]  # По краям карты всегда стены.
            if cell == -1 or (cell == -2 and stock == 0):
                continue
            bit = bits.get((nx, ny), 0)
            new_stock = stock
            if cell == -2:
                new_stock -= 1
            elif bit and not (picked & bit):
                new_stock += 1
            state = (nx, ny, new_stock, picked | bit)
            if state not in seen:
                seen.add(state)
                queue.append((*state, action if first == "stay" else first))
    return "stay"
