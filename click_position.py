"""Selection overlay kept separate so it can be tested without opening windows."""


def select_click_position(parent=None, prompt="Click the Run button location once to select it.\nEscape cancels."):
    import tkinter as tk
    result = []
    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title("Choose automation click position")
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.25)
    root.configure(background="black", cursor="crosshair")
    tk.Label(root, text=prompt,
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


def select_name_region(parent):
    import tkinter as tk
    result, anchor = [], []
    overlay = tk.Toplevel(parent)
    overlay.attributes("-fullscreen", True)
    overlay.attributes("-topmost", True)
    overlay.attributes("-alpha", 0.3)
    canvas = tk.Canvas(overlay, bg="black", cursor="crosshair", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_text(30, 30, anchor="nw", fill="white", font=("Segoe UI", 18),
                       text="Drag around the name HEADER, including its colored background. Escape cancels.")
    rectangle = [None]

    def begin(event):
        anchor[:] = [event.x_root, event.y_root, event.x, event.y]
        if rectangle[0] is not None:
            canvas.delete(rectangle[0])
        rectangle[0] = canvas.create_rectangle(event.x, event.y, event.x, event.y, outline="cyan", width=3)

    def drag(event):
        if anchor:
            canvas.coords(rectangle[0], anchor[2], anchor[3], event.x, event.y)

    def finish(event):
        if anchor:
            left, right = sorted((int(anchor[0]), int(event.x_root)))
            top, bottom = sorted((int(anchor[1]), int(event.y_root)))
            if right - left >= 20 and bottom - top >= 10:
                result.append({"left": left, "top": top, "width": right - left, "height": bottom - top})
                overlay.destroy()

    canvas.bind("<ButtonPress-1>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", finish)
    overlay.bind("<Escape>", lambda event: overlay.destroy())
    overlay.grab_set()
    parent.wait_window(overlay)
    return result[0] if result else None
