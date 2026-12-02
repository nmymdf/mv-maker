import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from studio.app import main
    main()
