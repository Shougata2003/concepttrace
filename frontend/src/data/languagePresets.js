export const LANGUAGE_PRESETS = [
  {
    id: "python",
    label: "Python",
    parserLabel: "Python ast.parse",
    linkedListCode: `class Node:
    def __init__(self, data):
        self.data = data
        self.next = None


def traverse(head):
    temp = head
    while temp.next is not None:
        print(temp.data)
        temp = temp.next
`,
    loopCode: `def sum_pairs(nums):
    total = 0
    for i in range(len(nums) - 1):
        total += nums[i] + nums[i + 1]
    return total
`,
    studentAAnswer:
      "It prints the final node data (20) instead of skipping it, exits with temp == None instead of stopping on the tail node, and an empty list head = None runs safely without an AttributeError.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "c",
    label: "C",
    parserLabel: "Tree-sitter C CST",
    linkedListCode: `struct Node {
    int data;
    struct Node* next;
};

void traverse(struct Node* head) {
    struct Node* temp = head;
    while (temp->next != NULL) {
        printf("%d\\n", temp->data);
        temp = temp->next;
    }
}
`,
    loopCode: `int sum_array(int arr[], int n) {
    int total = 0;
    for (int i = 0; i < n; i++) {
        total += arr[i];
    }
    return total;
}
`,
    studentAAnswer:
      "The final node data is printed instead of skipped, the loop exits with temp == NULL instead of stopping at the tail node, and an empty list head == NULL runs safely without a Segmentation fault.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "cpp",
    label: "C++",
    parserLabel: "Tree-sitter C++ CST",
    linkedListCode: `struct Node {
    int data;
    Node* next;
};

void traverse(Node* head) {
    Node* temp = head;
    while (temp->next != nullptr) {
        std::cout << temp->data << "\\n";
        temp = temp->next;
    }
}
`,
    loopCode: `int sum_vector(const std::vector<int>& nums) {
    int total = 0;
    for (size_t i = 0; i < nums.size(); ++i) {
        total += nums[i];
    }
    return total;
}
`,
    studentAAnswer:
      "The final node is printed instead of skipped, temp exits at nullptr instead of the tail node, and an empty list head == nullptr runs safely without a Segmentation fault.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "java",
    label: "Java",
    parserLabel: "Tree-sitter Java CST",
    linkedListCode: `class LinkedListDemo {
    void traverse(Node head) {
        Node temp = head;
        while (temp.next != null) {
            System.out.println(temp.data);
            temp = temp.next;
        }
    }
}
`,
    loopCode: `class LoopDemo {
    int sum(int[] nums) {
        int total = 0;
        for (int i = 0; i < nums.length; i++) {
            total += nums[i];
        }
        return total;
    }
}
`,
    studentAAnswer:
      "It prints the final node too instead of skipping it, exits with temp == null, and an empty list head == null runs safely without throwing a NullPointerException.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "javascript",
    label: "JavaScript",
    parserLabel: "Tree-sitter JS CST",
    linkedListCode: `function traverse(head) {
    let temp = head;
    while (temp.next !== null) {
        console.log(temp.data);
        temp = temp.next;
    }
}
`,
    loopCode: `function sumArray(nums) {
    let total = 0;
    for (let i = 0; i < nums.length; i++) {
        total += nums[i];
    }
    return total;
}
`,
    studentAAnswer:
      "It prints the final node too instead of skipping it, exits with temp === null, and an empty list head = null runs safely without throwing a TypeError.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "rust",
    label: "Rust",
    parserLabel: "Tree-sitter Rust CST",
    linkedListCode: `fn traverse(head: Option<Box<Node>>) {
    let mut temp = head;
    while let Some(node) = temp.next {
        println!("{}", node.data);
        temp = node.next;
    }
}
`,
    loopCode: `fn sum_slice(nums: &[i32]) -> i32 {
    let mut total = 0;
    for val in nums.iter() {
        total += val;
    }
    total
}
`,
    studentAAnswer:
      "All nodes including the head and final node are visited, temp ends as None when the loop exits, and an empty list Option::None exits safely without a panic.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "go",
    label: "Go",
    parserLabel: "Tree-sitter Go CST",
    linkedListCode: `package main

func traverse(head *Node) {
    temp := head
    for temp.Next != nil {
        println(temp.Data)
        temp = temp.Next
    }
}
`,
    loopCode: `package main

func sumSlice(nums []int) int {
    total := 0
    for i := 0; i < len(nums); i++ {
        total += nums[i]
    }
    return total
}
`,
    studentAAnswer:
      "The final node is printed instead of skipped, temp exits as nil instead of stopping on the tail node, and an empty list head == nil runs safely without a panic.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
  {
    id: "typescript",
    label: "TypeScript",
    parserLabel: "Tree-sitter TS CST",
    linkedListCode: `function traverse(head: Node | null): void {
    let temp = head;
    while (temp.next !== null) {
        console.log(temp.data);
        temp = temp.next;
    }
}
`,
    loopCode: `function sumArray(nums: number[]): number {
    let total = 0;
    for (let i = 0; i < nums.length; i++) {
        total += nums[i];
    }
    return total;
}
`,
    studentAAnswer:
      "It prints the final node too instead of skipping it, exits with temp === null, and an empty list head = null runs safely without throwing a runtime TypeError.",
    studentBAnswer: "It moves through the list and prints the last node",
  },
];

export const LANGUAGE_MAP = Object.fromEntries(
  LANGUAGE_PRESETS.map((preset) => [preset.id, preset])
);
