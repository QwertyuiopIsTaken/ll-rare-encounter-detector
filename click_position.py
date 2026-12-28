"""Selection overlay kept separate so it can be tested without opening windows."""


def select_click_position(parent=None):
    import tkinter as tk
    result = []
    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title("Choose automation click position")
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.25)
    root.configure(background="black", cursor="crosshair")
    tk.Label(root, text="Click the Run button location once to select it.\nEscape cancels.",
             font=("Segoe UI", 20), fg="white", bg="black").pack(pady=30)

    def select(event):
        result.append((int(event.x_root), int(event.y_root)))
        root.destroy()

    root.bind("<Button-1>", select)
    root.bind("<Escape>", lambda event: root.destroy())
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    try:
        if parent is None:
            root.mainloop()
        else:
            root.grab_set()
            parent.wait_window(root)
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    return result[0] if result else None
