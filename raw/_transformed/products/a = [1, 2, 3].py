original = [100, 200, 300]
copy = original[:]     # Создаём копию
copy[1] = 999

print(original[1])     # 200 — ура, не изменился!
print(original is copy) # False — это разные объекты!
print(original == copy) # False — [100,200,300] vs [100,999,300]