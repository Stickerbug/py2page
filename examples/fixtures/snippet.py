def scale(items,factor=2):
    return [x*factor for x in items if x!=0]

print( scale([1, 3,5,0, 8],3) )
