class Node:
    def __init__(self, data):
        self.data = data
        self.next = None


def traverse(head):
    temp = head
    while temp.next is not None:
        print(temp.data)
        temp = temp.next
