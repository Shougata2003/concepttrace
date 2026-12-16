export const TOPIC_PRESETS = [
  { id: "linked_list", label: "Linked List Traversal" },
  { id: "recursion", label: "Recursion (Factorial)" },
  { id: "binary_search", label: "Binary Search" },
  { id: "bubble_sort", label: "Bubble Sort" },
  { id: "loop_conditionals", label: "Loop & Conditionals" },
];

export const LANGUAGE_PRESETS = [
  {
    id: "python",
    label: "Python",
    parserLabel: "Python ast.parse",
    topics: {
      linked_list: `class Node:
    def __init__(self, data):
        self.data = data
        self.next = None


def traverse(head):
    temp = head
    while temp.next is not None:
        print(temp.data)
        temp = temp.next
`,
      recursion: `def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)


result = factorial(4)
print(result)
`,
      binary_search: `def binary_search(arr, target):
    low = 0
    high = len(arr) - 1
    while low <= high:
        mid = (low + high) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1


idx = binary_search([2, 5, 8, 12, 16, 23], 16)
print(idx)
`,
      bubble_sort: `def bubble_sort(arr):
    n = len(arr)
    for i in range(n - 1):
        for j in range(n - 1 - i):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
    return arr


sorted_nums = bubble_sort([5, 2, 8, 1])
print(sorted_nums)
`,
      loop_conditionals: `def sum_evens(nums):
    total = 0
    for x in nums:
        if x % 2 == 0:
            total += x
    return total


print(sum_evens([3, 4, 7, 10]))
`,
    },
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
    topics: {
      linked_list: `struct Node {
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
      recursion: `int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}
`,
      binary_search: `int binary_search(int arr[], int n, int target) {
    int low = 0;
    int high = n - 1;
    while (low <= high) {
        int mid = (low + high) / 2;
        if (arr[mid] == target) {
            return mid;
        }
        if (arr[mid] < target) {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    return -1;
}
`,
      bubble_sort: `void bubble_sort(int arr[], int n) {
    for (int i = 0; i < n - 1; i++) {
        for (int j = 0; j < n - 1 - i; j++) {
            if (arr[j] > arr[j + 1]) {
                int tmp = arr[j];
                arr[j] = arr[j + 1];
                arr[j + 1] = tmp;
            }
        }
    }
}
`,
      loop_conditionals: `int sum_evens(int arr[], int n) {
    int total = 0;
    for (int i = 0; i < n; i++) {
        if (arr[i] % 2 == 0) {
            total += arr[i];
        }
    }
    return total;
}
`,
    },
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
    topics: {
      linked_list: `struct Node {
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
      recursion: `int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}
`,
      binary_search: `int binary_search(const std::vector<int>& arr, int target) {
    int low = 0;
    int high = static_cast<int>(arr.size()) - 1;
    while (low <= high) {
        int mid = (low + high) / 2;
        if (arr[mid] == target) {
            return mid;
        }
        if (arr[mid] < target) {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    return -1;
}
`,
      bubble_sort: `void bubble_sort(std::vector<int>& arr) {
    for (size_t i = 0; i + 1 < arr.size(); ++i) {
        for (size_t j = 0; j + 1 < arr.size() - i; ++j) {
            if (arr[j] > arr[j + 1]) {
                std::swap(arr[j], arr[j + 1]);
            }
        }
    }
}
`,
      loop_conditionals: `int sum_evens(const std::vector<int>& nums) {
    int total = 0;
    for (size_t i = 0; i < nums.size(); ++i) {
        if (nums[i] % 2 == 0) {
            total += nums[i];
        }
    }
    return total;
}
`,
    },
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
    topics: {
      linked_list: `class LinkedListDemo {
    void traverse(Node head) {
        Node temp = head;
        while (temp.next != null) {
            System.out.println(temp.data);
            temp = temp.next;
        }
    }
}
`,
      recursion: `class RecursionDemo {
    int factorial(int n) {
        if (n <= 1) {
            return 1;
        }
        return n * factorial(n - 1);
    }
}
`,
      binary_search: `class SearchDemo {
    int binarySearch(int[] arr, int target) {
        int low = 0;
        int high = arr.length - 1;
        while (low <= high) {
            int mid = (low + high) / 2;
            if (arr[mid] == target) {
                return mid;
            }
            if (arr[mid] < target) {
                low = mid + 1;
            } else {
                high = mid - 1;
            }
        }
        return -1;
    }
}
`,
      bubble_sort: `class SortDemo {
    void bubbleSort(int[] arr) {
        for (int i = 0; i < arr.length - 1; i++) {
            for (int j = 0; j < arr.length - 1 - i; j++) {
                if (arr[j] > arr[j + 1]) {
                    int tmp = arr[j];
                    arr[j] = arr[j + 1];
                    arr[j + 1] = tmp;
                }
            }
        }
    }
}
`,
      loop_conditionals: `class LoopDemo {
    int sumEvens(int[] nums) {
        int total = 0;
        for (int i = 0; i < nums.length; i++) {
            if (nums[i] % 2 == 0) {
                total += nums[i];
            }
        }
        return total;
    }
}
`,
    },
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
    topics: {
      linked_list: `function traverse(head) {
    let temp = head;
    while (temp.next !== null) {
        console.log(temp.data);
        temp = temp.next;
    }
}
`,
      recursion: `function factorial(n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}
`,
      binary_search: `function binarySearch(arr, target) {
    let low = 0;
    let high = arr.length - 1;
    while (low <= high) {
        const mid = Math.floor((low + high) / 2);
        if (arr[mid] === target) {
            return mid;
        }
        if (arr[mid] < target) {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    return -1;
}
`,
      bubble_sort: `function bubbleSort(arr) {
    for (let i = 0; i < arr.length - 1; i++) {
        for (let j = 0; j < arr.length - 1 - i; j++) {
            if (arr[j] > arr[j + 1]) {
                const tmp = arr[j];
                arr[j] = arr[j + 1];
                arr[j + 1] = tmp;
            }
        }
    }
    return arr;
}
`,
      loop_conditionals: `function sumEvens(nums) {
    let total = 0;
    for (let i = 0; i < nums.length; i++) {
        if (nums[i] % 2 === 0) {
            total += nums[i];
        }
    }
    return total;
}
`,
    },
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
    topics: {
      linked_list: `fn traverse(head: Option<Box<Node>>) {
    let mut temp = head;
    while let Some(node) = temp.next {
        println!("{}", node.data);
        temp = node.next;
    }
}
`,
      recursion: `fn factorial(n: u64) -> u64 {
    if n <= 1 {
        return 1;
    }
    n * factorial(n - 1)
}
`,
      binary_search: `fn binary_search(arr: &[i32], target: i32) -> isize {
    let mut low: isize = 0;
    let mut high: isize = arr.len() as isize - 1;
    while low <= high {
        let mid = (low + high) / 2;
        if arr[mid as usize] == target {
            return mid;
        }
        if arr[mid as usize] < target {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    -1
}
`,
      bubble_sort: `fn bubble_sort(arr: &mut [i32]) {
    let n = arr.len();
    for i in 0..n.saturating_sub(1) {
        for j in 0..(n - 1 - i) {
            if arr[j] > arr[j + 1] {
                arr.swap(j, j + 1);
            }
        }
    }
}
`,
      loop_conditionals: `fn sum_evens(nums: &[i32]) -> i32 {
    let mut total = 0;
    for val in nums.iter() {
        if val % 2 == 0 {
            total += val;
        }
    }
    total
}
`,
    },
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
    topics: {
      linked_list: `package main

func traverse(head *Node) {
    temp := head
    for temp.Next != nil {
        println(temp.Data)
        temp = temp.Next
    }
}
`,
      recursion: `package main

func factorial(n int) int {
    if n <= 1 {
        return 1
    }
    return n * factorial(n-1)
}
`,
      binary_search: `package main

func binarySearch(arr []int, target int) int {
    low := 0
    high := len(arr) - 1
    for low <= high {
        mid := (low + high) / 2
        if arr[mid] == target {
            return mid
        }
        if arr[mid] < target {
            low = mid + 1
        } else {
            high = mid - 1
        }
    }
    return -1
}
`,
      bubble_sort: `package main

func bubbleSort(arr []int) {
    n := len(arr)
    for i := 0; i < n-1; i++ {
        for j := 0; j < n-1-i; j++ {
            if arr[j] > arr[j+1] {
                arr[j], arr[j+1] = arr[j+1], arr[j]
            }
        }
    }
}
`,
      loop_conditionals: `package main

func sumEvens(nums []int) int {
    total := 0
    for i := 0; i < len(nums); i++ {
        if nums[i]%2 == 0 {
            total += nums[i]
        }
    }
    return total
}
`,
    },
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
    topics: {
      linked_list: `function traverse(head: Node | null): void {
    let temp = head;
    while (temp.next !== null) {
        console.log(temp.data);
        temp = temp.next;
    }
}
`,
      recursion: `function factorial(n: number): number {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}
`,
      binary_search: `function binarySearch(arr: number[], target: number): number {
    let low = 0;
    let high = arr.length - 1;
    while (low <= high) {
        const mid = Math.floor((low + high) / 2);
        if (arr[mid] === target) {
            return mid;
        }
        if (arr[mid] < target) {
            low = mid + 1;
        } else {
            high = mid - 1;
        }
    }
    return -1;
}
`,
      bubble_sort: `function bubbleSort(arr: number[]): number[] {
    for (let i = 0; i < arr.length - 1; i++) {
        for (let j = 0; j < arr.length - 1 - i; j++) {
            if (arr[j] > arr[j + 1]) {
                const tmp = arr[j];
                arr[j] = arr[j + 1];
                arr[j + 1] = tmp;
            }
        }
    }
    return arr;
}
`,
      loop_conditionals: `function sumEvens(nums: number[]): number {
    let total = 0;
    for (let i = 0; i < nums.length; i++) {
        if (nums[i] % 2 === 0) {
            total += nums[i];
        }
    }
    return total;
}
`,
    },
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

export function getTopicCode(language, topicId) {
  const langPreset = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;
  return langPreset.topics?.[topicId] || langPreset.linkedListCode;
}
